from __future__ import annotations

import contextvars
import functools
import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, fields
from pathlib import Path
from typing import NamedTuple, TypeVar

from dev_setup import verbose
from dev_setup.base import Tool

# Auto-inferred requires per install type (re-derived on load, not persisted)
AUTO_REQUIRES = {
    "npm": ["nvm"],
    "pip": ["uv"],
    "uvx": ["uv"],
}

# dataclass field name -> catalog YAML key (only where they differ)
_YAML_KEY = {"install_type": "type"}
# fields that are identity/metadata, always persisted
_ALWAYS_PERSIST = ("name", "description", "category", "install_type")
# fields never read from / written to the catalog
_NON_CATALOG = ("key", "builtin")


@dataclass
class UpdateStatus:
    """Best-effort result of probing whether a newer version is available.

    `available` is None when the install type has no reliable way to check
    (script/bash) or the probe itself failed (offline, missing tool, etc).

    `note` is a short human reason a checker could not answer ("not installed via `uv
    tool`"). Checkers set it only where they actually know why; it is empty otherwise.
    """

    current: str = ""
    latest: str = ""
    available: bool | None = None
    note: str = ""


def run_log_path() -> Path:
    """Where failure output lives: the current/last action log file, or the runs
    directory itself when no action has logged yet. Display-only — callers print
    it under a failure, nobody opens it here."""
    from dev_setup import runner

    return runner.last_log_path() or runner.runs_dir()


def _run_env() -> dict[str, str]:
    """Child env for a *managed* (session-isolated, no-tty) state-changing run.

    `DEBIAN_FRONTEND=noninteractive` keeps debconf frontends — a dpkg conffile
    question, needrestart — from opening a prompt on the tty mid-install. For
    commands run *through* sudo the variable is passed as a sudo env assignment
    instead (see _managed_argv) — sudo's env_reset filters the process env.
    `SUDO_ASKPASS` is dropped: a leftover askpass helper could spawn a GUI/agent
    prompt for a sudo nested where `sudo -n` can't reach — better it fails fast
    than waits on input nobody can give. Passthrough children get the ambient
    environment unchanged instead.
    """
    env = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
    env.pop("SUDO_ASKPASS", None)
    return env


# A single output line the view holds between feed() calls is capped — a
# line-buffering bug is not allowed to grow memory unboundedly.
_LINE_BUF_CHARS = 8192

# Set by _run_bash_script / _action_privilege: whether the current child may be
# doing privileged work (decides the no-SIGKILL termination policy).
_run_privileged: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "devstuff_run_privileged", default=False
)

# Only install has a complete retry command here. An update may carry a pin.
_install_key: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "devstuff_install_key", default=None
)

# Diagnostic only. Never infer success, change the exit code or replay a
# command based on output (including output from downloaded scripts).
_SUDO_INPUT_ERROR = re.compile(
    r"^sudo(?:-rs)?:\s*(?:a password is required|a terminal is required|"
    r"no tty present|no password was provided|sorry, you must have a tty)",
    re.IGNORECASE | re.MULTILINE,
)


def _sudo_input_hint() -> str:
    from dev_setup import runner

    reason = "sudo needs authentication. Managed installers cannot prompt for a password."
    if runner.is_machine_mode():
        return f"{reason} Machine mode requires noninteractive sudo access."
    from dev_setup.settings import terminal_input_requested

    if terminal_input_requested():
        reason += " Terminal input requires both stdin and stderr attached to a terminal."
    key = _install_key.get()
    if key:
        return (
            f"{reason} If you trust this installer, retry in a terminal:\n"
            f"DEVSTUFF_TERMINAL_INPUT=1 devstuff install {shlex.quote(key)}"
        )
    return f"{reason} For trusted commands, retry in a terminal with DEVSTUFF_TERMINAL_INPUT=1."


def _managed_argv(argv: list[str]) -> list[str]:
    """Argv for a *managed* (session-isolated, no-tty) child.

    A devstuff-owned top-level `sudo` becomes `sudo -n`: the child has no
    controlling terminal, so an interactive prompt would die on "no tty"
    anyway — -n makes that failure fast and explicit instead of a wait that
    reads as a hang. For apt the noninteractive frontend goes as a sudo env
    assignment, which sudo honors where it filters the process env. Scripts
    containing sudo are opaque and untouched — for them the managed context
    (no tty, no stdin, no SUDO_ASKPASS) is what makes a hidden prompt fail
    fast instead of hang."""
    if not argv or os.path.basename(argv[0]) != "sudo":
        return argv
    rest = argv[1:]
    if rest and rest[0] == "apt-get":
        rest = ["DEBIAN_FRONTEND=noninteractive", *rest]
    return ["sudo", "-n", *rest]


def _privileged_argv(argv: list[str]) -> bool:
    """May this child run a root transaction? Decides whether termination may
    ever escalate to SIGKILL — it may not for privileged work. `sudo` anywhere
    in the argv counts; script bodies are flagged by _run_bash_script instead."""
    if _run_privileged.get():
        return True
    if argv and os.path.basename(argv[0]) == "sudo":
        return True
    return any("sudo" in a for a in argv[1:])


def _emits_xtrace(argv: list[str]) -> bool:
    return bool(argv) and os.path.basename(argv[0]) == "bash" and "-x" in argv[1:]


def _run(cmd: list, *, cwd: Path | None = None, timeout: float | None = None) -> None:
    """Run a state-changing command (install/remove/update). Raises RuntimeError on failure.

    Every render mode runs through runner.run's one supervised lifecycle; only
    presentation differs here: the active task view gets fed line-split output,
    -v/-vv streams the raw text to stderr, and quiet mode relies on the runner's
    bounded tail for the failure message. Machine mode never gets a view, a
    stream, or a passthrough. `timeout` exists for bounded operations (the apt
    refresh passes 180); ordinary installs run unbounded.
    """
    from dev_setup import runner, ui

    verbose.command(cmd, cwd=cwd)
    passthrough = runner.passthrough_allowed()
    argv = _managed_argv([str(c) for c in cmd]) if not passthrough else [str(c) for c in cmd]
    machine = runner.is_machine_mode()
    view = None if machine else ui.current_view()
    stream = verbose.enabled() and not machine
    privileged = _privileged_argv(argv)
    buf = ""

    def on_output(text: str) -> None:
        nonlocal buf
        if stream:
            try:
                sys.stderr.write(text)
                sys.stderr.flush()
            except OSError:
                pass
        if view is None:
            return
        buf += text
        while len(buf) > _LINE_BUF_CHARS:
            view.feed(buf[:_LINE_BUF_CHARS], partial=True)
            buf = buf[_LINE_BUF_CHARS:]
        *done, buf = re.split(r"\r\n|\r|\n", buf)
        for line in done:
            view.feed(line)
        if buf:
            view.feed(buf, partial=True)

    try:
        # At -vv a `bash -x` script's xtrace output is still streamed to stderr,
        # but the expanded trace is not persisted — secrets would leak into it.
        with runner.suppress_log_output() if _emits_xtrace(argv) else nullcontext():
            runner.run(
                argv,
                cwd=cwd,
                # Passthrough owns the terminal: ambient env, no askpass removal
                # — a sudo inside it is supposed to be able to prompt.
                env=None if passthrough else _run_env(),
                on_output=on_output,
                on_draining=(
                    (lambda: view.set_activity("Finishing output"))
                    if view is not None
                    else None
                ),
                timeout=timeout,
                privileged=privileged,
                passthrough=passthrough,
            )
    except runner.Failed as e:
        # The runner's tail belongs to *this* command — the view's error buffer
        # may hold a previous command's lines or miss a final no-newline write.
        # When streaming, the output already went by — don't repeat it.
        msg = f"exit code {e.rc}" if stream else e.tail.strip() or f"exit code {e.rc}"
        if not passthrough and _SUDO_INPUT_ERROR.search(e.tail):
            msg += "\n" + _sudo_input_hint()
        # Keep the type: _run_apt_update tolerates Failed but not TimedOut.
        raise runner.Failed(e.rc, e.tail, message=msg) from e
    if view is not None and buf:
        view.feed(buf)


def _may_need_sudo(tool: GenericTool, action: str) -> bool:
    """Best-effort: will this action reach sudo? The same guess `profile apply`'s
    plan warning makes — apt always does, script bodies are grepped. A `script`
    tool's install/update body isn't known until after the download — inside
    the view, too late — so it's assumed to elevate; its remove runs the
    greppable `remove_script` like everyone else's."""
    if tool.install_type == "apt":
        return True
    if tool.install_type == "script" and action != "remove":
        return True
    # getattr: needs_sudo is Tool-typed for callers; non-script Tool
    # implementations have no script fields to grep.
    scripts = {
        "install": (
            getattr(tool, "install_script", ""),
            getattr(tool, "git_install_cmd", ""),
        ),
        "remove": (
            getattr(tool, "remove_script", ""),
            getattr(tool, "git_remove_cmd", ""),
        ),
        # update for script/bash is a reinstall of the install path
        "update": (
            getattr(tool, "install_script", ""),
            getattr(tool, "git_install_cmd", ""),
        ),
    }.get(action, ())
    return any("sudo" in s for s in scripts if s)


def needs_sudo(tool: Tool, action: str = "install") -> bool:
    """Public read of _may_need_sudo for UI tags (`list`, the install picker).

    Same best-effort guess: it tags what installing *would* do, so a bash tool
    whose script greps clean reads "user" even on a host that has sudo."""
    return _may_need_sudo(tool, action)


# Install types whose children can do privileged work we cannot see by
# scanning argv: opaque script bodies, git clone hooks, and package lifecycle
# scripts (maintainer scripts, npm lifecycle hooks). They get the no-SIGKILL
# termination precaution even when no literal `sudo` appears.
_OPAQUE_PRIVILEGED_TYPES = {"apt", "script", "bash", "git", "npm", "pip", "uvx"}


@contextmanager
def _action_privilege(tool: GenericTool, action: str) -> Generator[None, None, None]:
    """Mark the action's managed children as potentially privileged.

    There is no sudo *preflight*: a detached `sudo -n -v` can't prove the
    per-command authorization sudo actually checks, and it falsely rejected
    scoped NOPASSWD rules. Instead `_may_need_sudo`'s advisory guess plus the
    opaque-type set decide whether termination may ever escalate to SIGKILL —
    owned commands still get `sudo -n` rewriting, opaque bodies don't, and
    real auth failures surface as the child's own exit + tail.
    """
    privileged = _may_need_sudo(tool, action) or tool.install_type in (
        _OPAQUE_PRIVILEGED_TYPES
    )
    tokens = (
        _run_privileged.set(privileged),
        _install_key.set(tool.key if action == "install" else None),
    )
    try:
        yield
    finally:
        _run_privileged.reset(tokens[0])
        _install_key.reset(tokens[1])


def _probe(cmd: list, *, log_at: int = verbose.TRACE, **kwargs) -> subprocess.CompletedProcess:
    """Run a command whose output we capture rather than stream, and don't raise on.

    Used for read-only probes (version checks, dpkg queries, …) and for the few
    best-effort actions whose failure is deliberately ignored. Verbosity only adds
    logging here, and by default only at -vv: probes fire constantly — one or more per
    tool on every `list` — and would bury the actual work at -v. `log_at=verbose.VERBOSE`
    marks the ones that are real actions the user should see at -v.
    """
    kwargs.setdefault("capture_output", True)
    verbose.command(cmd, cwd=kwargs.get("cwd"), minimum=log_at)
    proc = subprocess.run(cmd, **kwargs)
    if verbose.enabled(verbose.TRACE):
        out = "".join(
            part for part in (proc.stdout, proc.stderr) if isinstance(part, str)
        )
        verbose.result(proc.returncode, out)
    return proc


@dataclass
class GenericTool(Tool):
    key: str = ""
    name: str = ""
    description: str = ""
    category: str = "custom"
    install_type: str = "unknown"
    check_cmd: str = ""
    version_cmd: str = ""
    npm_name: str = ""
    pip_name: str = ""
    # uvx/pip only. `uv tool install` exposes console scripts of the *requested*
    # package alone, so a package whose entry points live in a dependency (ansible's
    # live in ansible-core) needs uv_executables_from or it installs nothing usable.
    uv_with: list | None = None
    uv_executables_from: list | None = None
    uv_python: str = ""
    git_url: str = ""
    git_install_cmd: str = ""
    git_remove_cmd: str = ""
    apt_packages: str = ""
    script_url: str = ""
    sha256: str = ""
    install_script: str = ""
    remove_script: str = ""
    help_cmd: str = ""
    docs_url: str = ""
    # Catalog key of the tool that manages this one's installs (uv, nvm, …) when
    # the install type doesn't imply one — see managers.py for what it drives.
    managed_by: str = ""
    requires: list | None = None
    builtin: bool = False

    def __post_init__(self) -> None:
        if not self.name:
            self.name = self.key
        if self.requires is None:
            self.requires = list(AUTO_REQUIRES.get(self.install_type, []))
        # Normalise to lists so the installer can iterate without None checks. Both
        # stay falsy when unset, so to_dict() still omits them.
        if self.uv_with is None:
            self.uv_with = []
        if self.uv_executables_from is None:
            self.uv_executables_from = []

    @classmethod
    def from_dict(cls, data: dict, key: str) -> GenericTool:
        kwargs = {
            f.name: data.get(_YAML_KEY.get(f.name, f.name), f.default)
            for f in fields(cls)
            if f.name not in _NON_CATALOG and f.name != "requires"
        }
        # `requires` default is None (auto-derive); dict may carry an explicit list
        kwargs["requires"] = data.get("requires")
        return cls(key=key, **kwargs)

    def to_dict(self) -> dict:
        d: dict = {}
        for f in fields(self):
            if f.name in _NON_CATALOG or f.name == "requires":
                continue
            val = getattr(self, f.name)
            if f.name in _ALWAYS_PERSIST or val:
                d[_YAML_KEY.get(f.name, f.name)] = val
        # Only persist explicit requires — auto-inferred ones are re-derived on load
        if self.requires is not None and self.requires != AUTO_REQUIRES.get(self.install_type, []):
            d["requires"] = self.requires
        return d

    def save(self) -> None:
        from dev_setup import catalog
        catalog.save_user_tool(self.key, self.to_dict())

    # -- Strategy dispatch ----------------------------------------------------

    def is_installed(self) -> bool:
        if self.check_cmd:
            return _check_cmd_installed(self.check_cmd, install_type=self.install_type)
        checker = _CHECKERS.get(self.install_type)
        return checker(self) if checker else False

    def plan_items(self, action: str = "install", version: str | None = None) -> list:
        """Resolved preview of what `action` will run — real argv where the type
        is deterministic (apt/npm/uvx/git), script body or URL for script/bash.
        Also drives the task-view phase count, so keep counts in step with the
        matching installer/remover/updater's `ui.phase` calls.
        """
        planner = _PLANNERS.get(self.install_type)
        if planner is None:
            return [("note", "", f"{action} via type '{self.install_type}'")]
        return planner(self, action, version)

    def install(self) -> str | None:
        installer = _INSTALLERS.get(self.install_type)
        if installer is None:
            raise RuntimeError(f"Unsupported install type: {self.install_type!r}")
        from dev_setup import runner, ui
        with (
            _action_privilege(self, "install"),
            runner.action_log(self.key, "install"),
            ui.task_view(
                f"Installing {self.name}", total=len(self.plan_items("install")) + 1,
                force_plain=runner.passthrough_allowed(),
            )
            if not runner.is_machine_mode()
            else nullcontext(),
        ):
            installer(self)
            with ui.phase("Verify install"):
                # The catalog's declared postcondition, not the display
                # version: `docker`'s check_cmd covers the Compose plugin a
                # bare `docker --version` would never notice missing. A tool
                # with no declared check keeps the get_version fallback below —
                # broader verification discovery is a follow-up.
                if self.check_cmd and not _check_cmd_installed(
                    self.check_cmd, install_type=self.install_type, strict=True
                ):
                    raise RuntimeError(
                        f"{self.name}: command completed, but the catalog "
                        "install check did not pass."
                    )
                version = self.get_version()
        return version or None

    def remove(self) -> None:
        remover = _REMOVERS.get(self.install_type)
        if remover is None:
            raise RuntimeError(f"Unsupported remove type: {self.install_type!r}")
        from dev_setup import runner, ui
        with (
            _action_privilege(self, "remove"),
            runner.action_log(self.key, "remove"),
            ui.task_view(
                f"Removing {self.name}", total=len(self.plan_items("remove")),
                force_plain=runner.passthrough_allowed(),
            )
            if not runner.is_machine_mode()
            else nullcontext(),
        ):
            remover(self)

    def update(self, version: str | None = None) -> str | None:
        """Update an already-installed tool to the latest (or a specified) version."""
        updater = _UPDATERS.get(self.install_type)
        if updater is None:
            raise RuntimeError(f"Unsupported update type: {self.install_type!r}")
        from dev_setup import runner, ui
        with (
            _action_privilege(self, "update"),
            runner.action_log(self.key, "update"),
            ui.task_view(
                f"Updating {self.name}", total=len(self.plan_items("update", version)) + 1,
                force_plain=runner.passthrough_allowed(),
            )
            if not runner.is_machine_mode()
            else nullcontext(),
        ):
            updater(self, version)
            with ui.phase("Verify"):
                if self.check_cmd and not _check_cmd_installed(
                    self.check_cmd, install_type=self.install_type, strict=True
                ):
                    raise RuntimeError(
                        f"{self.name}: command completed, but the catalog "
                        "install check did not pass."
                    )
                new_version = self.get_version()
        return new_version or None

    def check_for_update(self) -> UpdateStatus:
        """Best-effort probe for a newer version. Never raises."""
        checker = _UPDATE_CHECKERS.get(self.install_type)
        if checker is None:
            return UpdateStatus()
        try:
            return checker(self)
        except Exception:
            return UpdateStatus()

    def get_version(self) -> str:
        # Prefer explicit version_cmd; fall through to check_cmd / type-derived cmd
        cmd = self.version_cmd or (
            self.check_cmd if _is_simple_command(self.check_cmd or "") else ""
        ) or _type_cmd(self)

        # A version_cmd with arguments is the whole probe, run verbatim
        # (`version_cmd: /usr/local/go/bin/go version` — go's version printer
        # is a subcommand).
        if cmd and not _is_simple_command(cmd):
            try:
                r = _probe(shlex.split(cmd), capture_output=True, text=True, timeout=5)
                if r.returncode == 0 and r.stdout.strip():
                    return r.stdout.strip().splitlines()[0]
            except Exception:
                pass
            return "installed"

        if cmd and shutil.which(cmd):
            # No bare `version` positional here: a binary that treats it as
            # input has side effects — `mkcert version` parses it as a
            # hostname and generates cert files in the CWD. Subcommand-style
            # version printers must use an argumented version_cmd instead.
            for flag in ["--version", "-v"]:
                try:
                    r = _probe([cmd, flag], capture_output=True, text=True, timeout=5)
                    if r.returncode == 0 and r.stdout.strip():
                        return r.stdout.strip().splitlines()[0]
                except Exception:
                    pass
            return "installed"

        # Complex check_cmd (shell expression) — probe via login shell using tool key
        if self.check_cmd and not _is_simple_command(self.check_cmd):
            return _bash_version(self.key)

        return ""

    def installed_version(self) -> str:
        """The installed version as a clean string, read locally; "" if it cannot be had.

        Unlike `get_version()` this is meant for machine use: no free text, no network, never
        raises. Types with no reader (git, script, bash) return "" without running anything.
        """
        reader = _VERSION_READERS.get(self.install_type)
        if reader is None:
            return ""
        try:
            return reader(self)
        except Exception:
            return ""


# -- Install strategies --------------------------------------------------------


def _install_npm(tool: GenericTool) -> None:
    from dev_setup import ui
    if not tool.npm_name:
        raise RuntimeError("npm_name not set")
    with ui.phase(f"npm install -g {tool.npm_name}"):
        _run(["bash", "-lc", f"{_npm_init()} && npm install -g {shlex.quote(tool.npm_name)}"])


def _uv_install_flags(tool: GenericTool) -> list[str]:
    """Catalog uv_* fields as `uv tool install` flags.

    uv records all of these in the tool's uv-receipt.toml and re-applies them on
    `uv tool upgrade`, so they only need passing at install time.
    """
    flags: list[str] = []
    if tool.uv_python:
        flags += ["--python", tool.uv_python]
    for pkg in tool.uv_with or []:
        flags += ["--with", pkg]
    for pkg in tool.uv_executables_from or []:
        flags += ["--with-executables-from", pkg]
    return flags


def _install_uvx(tool: GenericTool) -> None:
    if not tool.pip_name:
        raise RuntimeError("pip_name not set")
    uv = shutil.which("uv")
    if not uv:
        raise RuntimeError(
            "uv is required to install uvx packages. "
            "Install it first: devstuff install uv"
        )
    from dev_setup import ui
    with ui.phase(f"uv tool install {tool.pip_name}"):
        _run([uv, "tool", "install"] + _uv_install_flags(tool) + [tool.pip_name])


def _install_git(tool: GenericTool) -> None:
    from dev_setup import ui
    if not tool.git_url:
        raise RuntimeError("git_url not set")
    dest = _git_clone_dest(tool.git_url)
    with ui.phase(f"git clone {tool.git_url}"):
        _run(["git", "clone", "--depth=1", tool.git_url, str(dest)])
    if tool.git_install_cmd:
        with ui.phase("post-clone install"):
            _run(["bash", "-c", tool.git_install_cmd], cwd=dest)


def _install_apt(tool: GenericTool) -> None:
    from dev_setup import ui
    if not tool.apt_packages:
        raise RuntimeError("apt_packages not set")
    with ui.phase("apt-get update"):
        _run_apt_update()
    with ui.phase(f"apt-get install {tool.apt_packages}"):
        _run(["sudo", "apt-get", "install", "-y"] + tool.apt_packages.split())


def _install_script_url(tool: GenericTool) -> None:
    from dev_setup import ui
    if not tool.script_url:
        raise RuntimeError("script_url not set")
    with ui.phase(f"download {tool.script_url}"):
        script = _download_script(tool.script_url, expected_sha256=tool.sha256)
    with ui.phase("run install script"):
        _run_bash_script(script)


def _install_bash(tool: GenericTool) -> None:
    from dev_setup import ui
    if not tool.install_script:
        raise RuntimeError("install_script not set")
    with ui.phase("run install script"):
        _run_bash_script(tool.install_script)


# -- Update strategies --------------------------------------------------------


def _update_npm(tool: GenericTool, version: str | None) -> None:
    from dev_setup import ui
    if not tool.npm_name:
        raise RuntimeError("npm_name not set")
    target = f"{tool.npm_name}@{version or 'latest'}"
    with ui.phase(f"npm install -g {target}"):
        _run(["bash", "-lc", f"{_npm_init()} && npm install -g {shlex.quote(target)}"])


def _update_uvx(tool: GenericTool, version: str | None) -> None:
    if not tool.pip_name:
        raise RuntimeError("pip_name not set")
    uv = shutil.which("uv")
    if not uv:
        raise RuntimeError(
            "uv is required to update uvx packages. "
            "Install it first: devstuff install uv"
        )
    # Both paths go through `uv tool install`, not `uv tool upgrade`.
    #
    # `uv tool upgrade` takes a tool *name*, not a requirement, so the pinned form
    # ("pkg==1.2.3") was read as the whole name and always failed. And it is a no-op
    # on an already-pinned tool ("Nothing to upgrade"), which would leave a user who
    # ever pinned with no way back to latest through devstuff. `install pkg@latest`
    # re-resolves *and* clears the pin in one call — measured against uv 0.11.21.
    #
    # Passing the uv_* flags on every update is deliberate: this writes a fresh
    # receipt, and re-deriving from the catalog means a newly added uv_with or
    # uv_executables_from takes effect on update rather than only on reinstall.
    target = f"{tool.pip_name}=={version}" if version else f"{tool.pip_name}@latest"
    cmd = [uv, "tool", "install", "--force"] + _uv_install_flags(tool) + [target]

    if version:
        from dev_setup import ui
        ui.warn(
            f"Pinning {tool.name} to {version}. It stays there until the next "
            f"'devstuff update {tool.key}' without --version, which moves it back "
            f"to the latest release."
        )

    from dev_setup import ui
    with ui.phase(f"uv tool install --force {target}"):
        _run(cmd)


def _update_apt(tool: GenericTool, version: str | None) -> None:
    from dev_setup import ui
    if not tool.apt_packages:
        raise RuntimeError("apt_packages not set")
    packages = tool.apt_packages.split()
    with ui.phase("apt-get update"):
        _run_apt_update()
    if version:
        if len(packages) != 1:
            raise RuntimeError(
                "Version pinning is only supported for apt tools with a single package."
            )
        with ui.phase(f"apt-get install {packages[0]}={version}"):
            _run(["sudo", "apt-get", "install", "-y", f"{packages[0]}={version}"])
    else:
        with ui.phase(f"apt-get install --only-upgrade {tool.apt_packages}"):
            _run(["sudo", "apt-get", "install", "--only-upgrade", "-y"] + packages)


def _update_git(tool: GenericTool, version: str | None) -> None:
    from dev_setup import ui
    if version:
        raise RuntimeError(
            "Version pinning is not supported for git tools (shallow clone). "
            f"Reinstall instead: devstuff remove {tool.key} && devstuff install {tool.key}"
        )
    if not tool.git_url:
        raise RuntimeError("git_url not set")
    dest = _git_clone_dest(tool.git_url)
    if not dest.exists():
        raise RuntimeError(f"{tool.name} clone not found at {dest}")
    with ui.phase("git pull"):
        _run(["git", "-C", str(dest), "pull"])
    if tool.git_install_cmd:
        with ui.phase("post-clone install"):
            _run(["bash", "-c", tool.git_install_cmd], cwd=dest)


def _update_script_url(tool: GenericTool, version: str | None) -> None:
    if version:
        raise RuntimeError("Version pinning is not supported for 'script' tools.")
    _install_script_url(tool)


def _update_bash(tool: GenericTool, version: str | None) -> None:
    if version:
        raise RuntimeError("Version pinning is not supported for 'bash' tools.")
    _install_bash(tool)


# -- Update-availability checks -------------------------------------------------
# Best-effort: each function returns UpdateStatus() (all-empty/unknown) rather
# than raising, so a probe failure just shows as "unknown" to the caller.


def _npm_installed_version(pkg: str) -> str:
    import json
    try:
        r = _probe(
            ["bash", "-lc", f"{_npm_init()} && npm list -g --depth=0 --json {shlex.quote(pkg)}"],
            capture_output=True, text=True, timeout=10,
        )
        data = json.loads(r.stdout or "{}")
        return data.get("dependencies", {}).get(pkg, {}).get("version", "")
    except Exception:
        return ""


def _npm_latest_version(pkg: str) -> str:
    try:
        r = _probe(
            ["bash", "-lc", f"{_npm_init()} && npm view {shlex.quote(pkg)} version"],
            capture_output=True, text=True, timeout=10,
        )
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def _check_update_npm(tool: GenericTool) -> UpdateStatus:
    if not tool.npm_name:
        return UpdateStatus()
    current = _npm_installed_version(tool.npm_name)
    latest = _npm_latest_version(tool.npm_name)
    if not latest:
        return UpdateStatus(current=current, note="couldn't fetch the latest version from npm")
    return UpdateStatus(current=current, latest=latest, available=bool(current) and current != latest)


_T = TypeVar("_T")

# Every `_once` probe, so `forget_probes` can drop them all without a list that has to be kept in
# step with the decorators by hand.
_MEMOS: list[Callable[[], object]] = []


def _once(fn: Callable[[], _T]) -> Callable[[], _T]:
    """Memoise a no-argument probe so concurrent first callers wait instead of racing.

    `functools.lru_cache` is not enough here: it caches *results*, so every thread that
    arrives before the first call returns misses and runs the subprocess itself. With
    `devstuff update` probing on an 8-worker pool, that was one `uv tool list --outdated`
    per uv tool rather than one per run (docs/specs/outdated, finding F-1).

    The answer is fixed for the life of the process, so nothing here may be called after
    something that changes it (an install or update) and expected to see the change. A
    caller that changes the machine and then reads it again calls `forget_probes()` between
    the two (docs/specs/profile-apply, finding F-4: an install succeeded and the memo kept
    reporting the tool as absent).
    """
    lock = threading.Lock()
    box: list[_T] = []

    @functools.wraps(fn)
    def wrapper() -> _T:
        with lock:
            if not box:
                box.append(fn())
            return box[0]

    def cache_clear() -> None:
        with lock:
            box.clear()

    wrapper.cache_clear = cache_clear  # type: ignore[attr-defined]
    _MEMOS.append(wrapper)
    return wrapper


def forget_probes() -> None:
    """Drop every memoised probe, so the next read of the machine is a fresh one.

    Call it after anything that installs, updates or removes a tool and before reading state
    that the change could have affected. Also drops the apt-lists freshness memo — a script
    may have added a repo, which the next apt install can only see after a real update.
    """
    global _apt_refreshed_at
    _apt_refreshed_at = None
    for memo in _MEMOS:
        memo.cache_clear()  # type: ignore[attr-defined]


class _Answer(NamedTuple):
    """What a shared probe learned: its data, or None plus the reason it couldn't answer."""

    data: dict[str, str] | None
    why: str = ""


def _env_true(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


@_once
def _uv_tool_versions() -> _Answer:
    """Package name -> installed version, for every `uv tool`. One call per process."""
    uv = shutil.which("uv")
    if not uv:
        return _Answer(None, "uv is not installed")
    try:
        r = _probe(
            [uv, "tool", "list", "--color", "never"], capture_output=True, text=True, timeout=15,
        )
    except Exception:
        return _Answer(None, "couldn't run `uv tool list`")
    if r.returncode != 0:
        return _Answer(None, "`uv tool list` failed")
    result: dict[str, str] = {}
    for line in r.stdout.splitlines():
        if line.startswith((" ", "-", "\t")):
            continue  # sub-lines (installed executables) under each tool
        m = re.match(r"^(\S+)\s+v?([\w.\-+]+)", line.strip())
        if m:
            result[m.group(1)] = m.group(2)
    return _Answer(result)


@_once
def _uv_outdated_map() -> _Answer:
    """Package name -> latest version, for every outdated `uv tool`. One call per process.

    A failed probe must not look like "nothing is outdated": `uv tool list --outdated`
    exits 2 with an error when it can't reach the index, and with empty stdout that would
    read as every tool being current. With `UV_OFFLINE` set it instead exits 0 and prints
    nothing — indistinguishable from a real "all current" — so the variable itself is the
    only signal we have, and we don't ask. (Measured 2026-10-10; docs/specs/outdated.)
    """
    if _env_true("UV_OFFLINE"):
        return _Answer(None, "uv is offline (UV_OFFLINE), so it can't look for newer versions")
    uv = shutil.which("uv")
    if not uv:
        return _Answer(None, "uv is not installed")
    try:
        r = _probe(
            [uv, "tool", "list", "--outdated", "--color", "never"],
            capture_output=True, text=True, timeout=20,
        )
    except Exception:
        return _Answer(None, "couldn't reach the package index")
    if r.returncode != 0:
        return _Answer(None, "couldn't reach the package index")
    result: dict[str, str] = {}
    for line in r.stdout.splitlines():
        if line.startswith((" ", "-", "\t")):
            continue
        m = re.match(r"^(\S+)\s+v?[\w.\-+]+\s*\[latest:\s*([\w.\-+]+)\]", line.strip())
        if m:
            result[m.group(1)] = m.group(2)
    return _Answer(result)


def _check_update_uvx(tool: GenericTool) -> UpdateStatus:
    if not tool.pip_name or not shutil.which("uv"):
        return UpdateStatus()
    installed = _uv_tool_versions()
    if installed.data is None:
        return UpdateStatus(note=installed.why)
    current = installed.data.get(tool.pip_name, "")
    if not current:
        # On PATH (so is_installed() passed) but not managed by `uv tool` — e.g. it came
        # from a project venv. We can't say what uv would upgrade it to.
        return UpdateStatus(note="not installed via `uv tool`")
    outdated = _uv_outdated_map()
    if outdated.data is None:
        return UpdateStatus(current=current, note=outdated.why)
    latest = outdated.data.get(tool.pip_name, "")
    if not latest:
        return UpdateStatus(current=current, available=False)
    return UpdateStatus(current=current, latest=latest, available=True)


def _apt_installed_version(pkg: str) -> str:
    """The installed version of an apt package, or "" — a local dpkg read, no network."""
    try:
        r = _probe(
            ["dpkg-query", "-W", "-f=${Version}", pkg], capture_output=True, text=True, timeout=10,
        )
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def _check_update_apt(tool: GenericTool) -> UpdateStatus:
    if not tool.apt_packages:
        return UpdateStatus()
    pkg = tool.apt_packages.split()[0]
    current = _apt_installed_version(pkg)
    try:
        r = _probe(["apt-cache", "policy", pkg], capture_output=True, text=True, timeout=10)
    except Exception:
        return UpdateStatus(current=current, note="couldn't run `apt-cache policy`")
    candidate = ""
    for line in r.stdout.splitlines():
        line = line.strip()
        if line.startswith("Candidate:"):
            candidate = line.split(":", 1)[1].strip()
            break
    if not candidate or candidate == "(none)":
        return UpdateStatus(current=current, note="apt has no candidate version (try `apt update`)")
    return UpdateStatus(current=current, latest=candidate, available=bool(current) and current != candidate)


def _check_update_git(tool: GenericTool) -> UpdateStatus:
    if not tool.git_url:
        return UpdateStatus()
    dest = _git_clone_dest(tool.git_url)
    if not dest.exists():
        return UpdateStatus(note=f"no clone found at {dest}")
    try:
        r = _probe(
            ["git", "-C", str(dest), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=10,
        )
        current = r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        current = ""
    try:
        r = _probe(
            ["git", "ls-remote", tool.git_url, "HEAD"], capture_output=True, text=True, timeout=10,
        )
        remote_full = r.stdout.split()[0] if r.returncode == 0 and r.stdout.strip() else ""
    except Exception:
        remote_full = ""
    if not remote_full:
        return UpdateStatus(current=current, note="couldn't reach the git remote")
    latest = remote_full[:7]
    if not current:
        return UpdateStatus(latest=latest)
    return UpdateStatus(current=current, latest=latest, available=not remote_full.startswith(current))


_UPDATE_CHECKERS: dict[str, Callable[[GenericTool], UpdateStatus]] = {
    "npm": _check_update_npm,
    "pip": _check_update_uvx,
    "uvx": _check_update_uvx,
    "apt": _check_update_apt,
    "git": _check_update_git,
}


def supports_update_check(install_type: str) -> bool:
    """Whether this install type has an update checker at all.

    Distinct from "the checker answered": a checker that fails returns the same empty
    UpdateStatus a missing one does, so the *type* is the only reliable way to tell
    "cannot be checked" from "the check failed".
    """
    return install_type in _UPDATE_CHECKERS


# -- Local installed-version readers ---------------------------------------------------------
# `get_version()` is the first line of `--version` output — free text such as
# 'bat 0.26.1 (979ba22)' — and the update checkers return a clean version only alongside a
# network lookup. A profile needs a clean version without either (docs/specs/profile, F-1, F-3),
# so these read it locally, per type, and say "" when they cannot. A type that cannot be pinned
# (git, script, bash) has no reader on purpose: a version we could not act on is not recorded.


def _read_npm(tool: GenericTool) -> str:
    return _npm_installed_version(tool.npm_name) if tool.npm_name else ""


def _read_uv(tool: GenericTool) -> str:
    # Shares the once-per-run `uv tool list` parse with the update checker.
    if not tool.pip_name:
        return ""
    return (_uv_tool_versions().data or {}).get(tool.pip_name, "")


def _read_apt(tool: GenericTool) -> str:
    packages = (tool.apt_packages or "").split()
    # With several packages there is no single "the version" (and such a tool cannot be pinned).
    return _apt_installed_version(packages[0]) if len(packages) == 1 else ""


_VERSION_READERS: dict[str, Callable[[GenericTool], str]] = {
    "npm": _read_npm,
    "pip": _read_uv,
    "uvx": _read_uv,
    "apt": _read_apt,
}

# Install types whose `update(version=...)` really installs that version. Explicit rather than
# discovered by calling `update` and catching the error — a read must not attempt a mutation to
# learn what it can do — and tied to the updaters by tests/test_pin_support.py, so it cannot
# quietly drift from them.
_PINNABLE_TYPES = frozenset({"npm", "pip", "uvx", "apt"})


def supports_pin(tool: GenericTool) -> bool:
    """Whether `update(version=...)` can install a specific version of this tool.

    npm, pip/uvx and apt can; git (shallow clone), script and bash cannot. An apt tool pins
    only when it names exactly one package — `update` refuses otherwise, and a profile entry
    has a single version to apply.
    """
    if tool.install_type not in _PINNABLE_TYPES:
        return False
    if tool.install_type == "apt":
        return len((tool.apt_packages or "").split()) == 1
    return True


# -- Remove strategies -----------------------------------------------------------


def _remove_npm(tool: GenericTool) -> None:
    from dev_setup import ui
    with ui.phase(f"npm uninstall -g {tool.npm_name}"):
        _run(["bash", "-lc", f"{_npm_init()} && npm uninstall -g {shlex.quote(tool.npm_name)}"])


def _remove_uvx(tool: GenericTool) -> None:
    from dev_setup import ui
    # An explicit remove_script wins, mirroring _remove_apt. Without this, a tool that
    # shares a pip_name with another entry (ansible-vault shares ansible's) would
    # uninstall the whole shared tool environment out from under it.
    if tool.remove_script:
        with ui.phase("run remove script"):
            _run_bash_script(tool.remove_script)
        return
    uv = shutil.which("uv")
    if not uv:
        raise RuntimeError(
            "uv is required to remove uvx packages. "
            "Install it first: devstuff install uv"
        )
    with ui.phase(f"uv tool uninstall {tool.pip_name}"):
        _run([uv, "tool", "uninstall", tool.pip_name])


def _remove_git(tool: GenericTool) -> None:
    from dev_setup import ui
    dest = _git_clone_dest(tool.git_url)
    if tool.git_remove_cmd:
        # Best-effort: the clone directory is removed below either way, so a remove
        # command that fails must not abort the removal.
        with ui.phase("run remove command"):
            _probe(["bash", "-c", tool.git_remove_cmd], cwd=dest, log_at=verbose.VERBOSE)
    if dest.exists():
        with ui.phase(f"rm -rf {dest}"):
            shutil.rmtree(dest)


def _remove_apt(tool: GenericTool) -> None:
    from dev_setup import ui
    if tool.remove_script:
        with ui.phase("run remove script"):
            _run_bash_script(tool.remove_script)
    else:
        with ui.phase(f"apt-get remove {tool.apt_packages}"):
            _run(["sudo", "apt-get", "remove", "-y"] + tool.apt_packages.split())


def _remove_script_url(tool: GenericTool) -> None:
    from dev_setup import ui
    if not tool.remove_script:
        raise RuntimeError(
            "No remove script defined for this script-installed package. "
            "Remove manually then run: devstuff delete " + tool.key
        )
    with ui.phase("run remove script"):
        _run_bash_script(tool.remove_script)


def _remove_bash(tool: GenericTool) -> None:
    from dev_setup import ui
    if not tool.remove_script:
        raise RuntimeError(
            f"No remove script defined for '{tool.key}'. "
            "Remove manually then run: devstuff delete " + tool.key
        )
    with ui.phase("run remove script"):
        _run_bash_script(tool.remove_script)


# -- Installed-state strategies ---------------------------------------------------


def _installed_npm(tool: GenericTool) -> bool:
    return bool(tool.npm_name) and _npm_global_installed(tool.npm_name)


def _installed_uvx(tool: GenericTool) -> bool:
    return bool(tool.pip_name) and shutil.which(tool.pip_name) is not None


def _installed_git(tool: GenericTool) -> bool:
    return bool(tool.git_url) and _git_clone_dest(tool.git_url).exists()


def _installed_apt(tool: GenericTool) -> bool:
    return bool(tool.apt_packages) and _apt_installed(tool.apt_packages.split()[0])


_INSTALLERS: dict[str, Callable[[GenericTool], None]] = {
    "npm": _install_npm,
    "pip": _install_uvx,
    "uvx": _install_uvx,
    "git": _install_git,
    "apt": _install_apt,
    "script": _install_script_url,
    "bash": _install_bash,
}

_REMOVERS: dict[str, Callable[[GenericTool], None]] = {
    "npm": _remove_npm,
    "pip": _remove_uvx,
    "uvx": _remove_uvx,
    "git": _remove_git,
    "apt": _remove_apt,
    "script": _remove_script_url,
    "bash": _remove_bash,
}

_CHECKERS: dict[str, Callable[[GenericTool], bool]] = {
    "npm": _installed_npm,
    "pip": _installed_uvx,
    "uvx": _installed_uvx,
    "git": _installed_git,
    "apt": _installed_apt,
}

_UPDATERS: dict[str, Callable[[GenericTool, str | None], None]] = {
    "npm": _update_npm,
    "pip": _update_uvx,
    "uvx": _update_uvx,
    "git": _update_git,
    "apt": _update_apt,
    "script": _update_script_url,
    "bash": _update_bash,
}


# -- Plan previews ------------------------------------------------------------------
# Each planner returns PlanItem tuples — (kind, label, detail) — rendered by
# ui.plan_panel before an action runs, and counted for the task-view progress
# bar. Commands get real resolved argv; script/bash show the body (or URL),
# since that's the honest preview of what will execute.


def _plan_npm(tool: GenericTool, action: str, version: str | None) -> list:
    if action == "remove":
        return [("cmd", "uninstall", f"npm uninstall -g {tool.npm_name}")]
    if action == "update":
        target = f"{tool.npm_name}@{version or 'latest'}"
        return [("cmd", "update", f"npm install -g {target}  (via nvm)")]
    return [("cmd", "install", f"npm install -g {tool.npm_name}  (via nvm)")]


def _plan_uvx(tool: GenericTool, action: str, version: str | None) -> list:
    import shlex as _shlex
    if action == "remove":
        if tool.remove_script:
            return [("script", "remove script", tool.remove_script)]
        return [("cmd", "uninstall", f"uv tool uninstall {tool.pip_name}")]
    flags = _uv_install_flags(tool)
    if action == "update":
        target = f"{tool.pip_name}=={version}" if version else f"{tool.pip_name}@latest"
        argv = ["uv", "tool", "install", "--force"] + flags + [target]
    else:
        argv = ["uv", "tool", "install"] + flags + [tool.pip_name]
    return [("cmd", action, _shlex.join(argv))]


def _plan_git(tool: GenericTool, action: str, version: str | None) -> list:
    dest = _git_clone_dest(tool.git_url)
    if action == "remove":
        items = []
        if tool.git_remove_cmd:
            items.append(("script", "remove command", tool.git_remove_cmd))
        items.append(("cmd", "delete clone", f"rm -rf {dest}"))
        return items
    if action == "update":
        items = [("cmd", "pull", f"git -C {dest} pull")]
        if tool.git_install_cmd:
            items.append(("cmd", "post-clone install", tool.git_install_cmd))
        return items
    items = [("cmd", "clone", f"git clone --depth=1 {tool.git_url} {dest}")]
    if tool.git_install_cmd:
        items.append(("cmd", "post-clone install", tool.git_install_cmd))
    return items


def _plan_apt(tool: GenericTool, action: str, version: str | None) -> list:
    if action == "remove":
        if tool.remove_script:
            return [("script", "remove script", tool.remove_script)]
        return [("cmd", "remove", f"sudo apt-get remove -y {tool.apt_packages}")]
    items = [("cmd", "apt update", "sudo apt-get update -q")]
    if action == "update":
        pkgs = tool.apt_packages.split()
        if version and len(pkgs) == 1:
            items.append(("cmd", "pin", f"sudo apt-get install -y {pkgs[0]}={version}"))
        else:
            items.append(
                ("cmd", "upgrade", f"sudo apt-get install --only-upgrade -y {tool.apt_packages}")
            )
    else:
        items.append(("cmd", "install", f"sudo apt-get install -y {tool.apt_packages}"))
    return items


def _plan_script(tool: GenericTool, action: str, version: str | None) -> list:
    if action == "remove":
        if tool.remove_script:
            return [("script", "remove script", tool.remove_script)]
        return [
            ("note", "", f"No remove script — remove manually, then: devstuff delete {tool.key}")
        ]
    items: list = []
    if action == "update":
        items.append(("note", "", "re-runs the full installer — script tools have no narrower update"))
    sha = f"  (sha256: {tool.sha256[:16]}…)" if tool.sha256 else ""
    items.append(("cmd", "download", f"fetch {tool.script_url}{sha}"))
    items.append(("note", "", "downloaded script runs via bash"))
    return items


def _plan_bash(tool: GenericTool, action: str, version: str | None) -> list:
    if action == "remove":
        if tool.remove_script:
            return [("script", "remove script", tool.remove_script)]
        return [
            ("note", "", f"No remove script — remove manually, then: devstuff delete {tool.key}")
        ]
    items = []
    if action == "update":
        items.append(("note", "", "re-runs the full installer — bash tools have no narrower update"))
    items.append(("script", "install script", tool.install_script))
    return items


_PLANNERS: dict[str, Callable[[GenericTool, str, str | None], list]] = {
    "npm": _plan_npm,
    "pip": _plan_uvx,
    "uvx": _plan_uvx,
    "git": _plan_git,
    "apt": _plan_apt,
    "script": _plan_script,
    "bash": _plan_bash,
}


# -- Helpers ----------------------------------------------------------------------


def _npm_global_installed(pkg: str) -> bool:
    try:
        r = _probe(
            ["bash", "-lc", f"{_npm_init()} && npm list -g --depth=0 {shlex.quote(pkg)}"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        return pkg in r.stdout
    except Exception:
        return False


# Last successful `apt-get update` this process. Batch installs used to refresh
# the lists once per apt tool — N packages cost N updates at 5-30s each. Lists
# younger than this are fresh enough for anything the same command run installs.
# None means "never refreshed" — not 0.0, which is a real monotonic time on a
# freshly booted machine and read the *first* refresh as already fresh.
_APT_REFRESH_MIN_S = 600.0
_apt_refreshed_at: float | None = None


def _run_apt_update() -> None:
    """Refresh apt's package lists. Deliberately non-fatal: a failing mirror shouldn't
    stop an install of a package that may already be cached. Skipped if the lists
    were refreshed within this process in the last few minutes."""
    global _apt_refreshed_at
    from dev_setup import runner, ui
    if _apt_refreshed_at is not None and (
        time.monotonic() - _apt_refreshed_at < _APT_REFRESH_MIN_S
    ):
        verbose.log("apt-get update skipped — lists refreshed moments ago")
        view = ui.current_view()
        if view is not None:
            view.feed("package lists already fresh — skipping update")
        return
    try:
        _run(["sudo", "apt-get", "update", "-q"], timeout=180)
    except runner.Failed:
        # Nonzero exit is tolerated — a dead mirror shouldn't block an install
        # whose package is already cached. A *timeout* is not tolerated: it
        # propagates rather than launching an apt transaction behind an
        # unresolved (possibly still-locked) update.
        warning = "apt-get update failed — continuing with existing package lists"
        runner.note(warning)
        verbose.log(warning)
        view = ui.current_view()
        if view is not None:
            view.feed(warning)
    else:
        _apt_refreshed_at = time.monotonic()


def _npm_init() -> str:
    return '. "$HOME/.nvm/nvm.sh" 2>/dev/null || true'


def _apt_installed(pkg: str) -> bool:
    try:
        r = _probe(["dpkg", "-s", pkg], capture_output=True, text=True)
        return "Status: install ok installed" in r.stdout
    except Exception:
        return False


def _git_clone_dest(url: str) -> Path:
    repo_name = url.rstrip("/").split("/")[-1].removesuffix(".git")
    return Path.home() / ".local" / "share" / "devstuff" / repo_name


def _download_script(url: str, *, expected_sha256: str = "") -> str:
    """Download a script over HTTPS and optionally verify its sha256."""
    import urllib.request

    verbose.log(f"downloading {url}")
    with urllib.request.urlopen(url, timeout=30) as resp:
        data = resp.read()
    verbose.trace(f"downloaded {len(data)} bytes, sha256 {hashlib.sha256(data).hexdigest()}")

    if expected_sha256:
        actual = hashlib.sha256(data).hexdigest()
        if actual != expected_sha256.lower():
            raise RuntimeError(
                f"Checksum mismatch for {url}\n"
                f"  expected: {expected_sha256.lower()}\n"
                f"  actual:   {actual}\n"
                "The script may have changed upstream — refusing to run it."
            )

    return data.decode("utf-8")


def _run_bash_script(script: str) -> None:
    import os
    import tempfile

    with tempfile.NamedTemporaryFile(mode="w", suffix=".sh", delete=False) as f:
        f.write(script)
        tmp = f.name
    verbose.trace(f"script → {tmp}")
    verbose.block(script)
    # Opaque bodies get the no-SIGKILL precaution unconditionally: a literal
    # `sudo` grep can't see `eval`, a helper function, or an installer that
    # escalates through its own binary.
    token = _run_privileged.set(True)
    try:
        # -x at -vv traces each expanded command to stderr as the script runs, which is
        # the only way to see where a downloaded installer actually failed.
        _run(["bash", *(["-x"] if verbose.enabled(verbose.TRACE) else []), tmp])
    finally:
        _run_privileged.reset(token)
        os.unlink(tmp)


def _type_cmd(tool: GenericTool) -> str:
    t = tool.install_type
    if t == "npm":
        return tool.npm_name
    if t in ("pip", "uvx"):
        return tool.pip_name
    return ""


def _is_simple_command(cmd: str) -> bool:
    return bool(cmd) and all(c not in cmd for c in " \t\n;&|$`'\"()<>")


def _bash_version(key: str) -> str:
    # See get_version: no bare `version` positional — `mkcert version` would
    # generate cert files.
    for flag in ["--version", "-v"]:
        try:
            r = _probe(
                [
                    "bash", "-lc",
                    f'. "$HOME/.nvm/nvm.sh" 2>/dev/null; {shlex.quote(key)} {flag} 2>/dev/null',
                ],
                capture_output=True, text=True, timeout=5,
            )
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.strip().splitlines()[0]
        except Exception:
            pass
    return ""


def _check_cmd_installed(
    cmd: str, *, install_type: str = "", strict: bool = False
) -> bool:
    """Run the catalog's declared install check. Shallow semantics: a simple
    command is a `command -v` (with a PATH fast path), anything else runs as a
    `bash -lc` line. `strict=True` is the post-install postcondition: a probe
    that could not run raises `could not verify` rather than reading as a
    negative. Non-strict callers (listings) keep indeterminate → False.

    `bash -lc` sources ~/.profile — an interactive command there (ssh-add,
    keychain, read) would hang the CLI; the 15s timeout bounds that, and the
    probe gets no stdin and its own session so it can never borrow the tty.
    """
    # Same nvm sourcing in both branches: `bash -lc` reads ~/.profile, whose
    # sourcing of ~/.bashrc (where nvm's init lives) returns early when the
    # shell is non-interactive — so an nvm-installed binary is never on PATH
    # without it.
    prefix = f"{_npm_init()} && " if install_type == "npm" else ""
    if _is_simple_command(cmd):
        if shutil.which(cmd) is not None:
            return True
        shell_line = f"{prefix}command -v {cmd} >/dev/null 2>&1"
    else:
        shell_line = f"{prefix}{cmd}"
    try:
        return _probe(
            ["bash", "-lc", shell_line],
            capture_output=True,
            timeout=15,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        ).returncode == 0
    except (subprocess.TimeoutExpired, OSError) as e:
        if strict:
            raise RuntimeError(
                f"could not verify the catalog install check ({e})"
            ) from e
        return False
    except Exception:
        if strict:
            raise
        return False
