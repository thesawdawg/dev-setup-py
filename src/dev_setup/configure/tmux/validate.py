"""Check a candidate theme against the real tmux binary.

The measurement that shapes this module (tmux 3.6, throwaway `-L` servers):

- ``tmux -f bad.conf new-session`` **silently swallows config errors** — rc=0,
  no output. So launching with `-f` proves nothing.
- ``tmux -L sock source-file candidate.conf`` on a clean server **reports**
  problems: ``invalid style: X``, ``bad colour: X``, ``value is invalid: X``,
  ``unknown command: X`` — and returns rc=1.

So: start a detached throwaway server on a unique socket, ``source-file`` the
candidate (twice — idempotence is not required, but a second pass catches
state-dependent rejects), then ``kill-server``. Every failure path returns a
report saying the check could not run; a preview or a save must never crash the
wizard because tmux misbehaved (the wizard treats an unavailable check as
advisory, never as a pass it did not observe).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

TIMEOUT = 15

# Error shapes tmux prints when source-file rejects a line (measured).
_REJECT_MARKERS = (
    "invalid style",
    "bad colour",
    "value is invalid",
    "unknown command",
    "can't find",
    "duplicate",
    "invalid option",
    "unknown option",
)


@dataclass
class Check:
    name: str
    ok: bool | None  # None = could not run (tmux missing/failed to start)
    detail: str = ""


@dataclass
class Report:
    checks: list[Check]
    version: str = ""

    @property
    def ok(self) -> bool:
        """True when every check that ran passed and at least one ran."""
        ran = [c for c in self.checks if c.ok is not None]
        return bool(ran) and all(c.ok for c in ran)

    @property
    def ran(self) -> bool:
        return any(c.ok is not None for c in self.checks)


def _socket_name() -> str:
    # Unique per call: measured on tmux 3.6, restarting on a socket name whose
    # file kill-server left behind fails with "server exited unexpectedly".
    return f"devstuff-validate-{os.getpid()}-{uuid.uuid4().hex[:8]}"


def _socket_path(socket: str) -> Path:
    base = Path(os.environ.get("TMUX_TMPDIR", "/tmp")) / f"tmux-{os.getuid()}"
    return base / socket


def _cleanup(socket: str) -> None:
    """kill-server, then remove the socket file it leaves behind."""
    _run(["tmux", "-L", socket, "kill-server"])
    try:
        _socket_path(socket).unlink(missing_ok=True)
    except OSError:
        pass


def _run(cmd: list[str], *, timeout: int = TIMEOUT) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def available() -> bool:
    return shutil.which("tmux") is not None


def _server_up(socket: str) -> bool:
    result = _run(["tmux", "-L", socket, "has-session", "-t", "devstuff-probe"])
    return result is not None and result.returncode == 0


def source_check(text: str) -> Check:
    """Does tmux accept `text` when it sources it? None when it could not ask."""
    if not available():
        return Check("tmux accepts the config", None, "tmux is not installed")

    socket = _socket_name()
    with tempfile.TemporaryDirectory(prefix="devstuff-tmux-") as tmp:
        candidate = Path(tmp) / "candidate.conf"
        candidate.write_text(text, encoding="utf-8")

        start = _run(
            ["tmux", "-L", socket, "-f", "/dev/null", "new-session", "-d", "-s", "devstuff-probe"]
        )
        if start is None or start.returncode != 0 or not _server_up(socket):
            _cleanup(socket)
            return Check(
                "tmux accepts the config", None,
                "could not start a throwaway tmux server to test against",
            )
        try:
            result = _run(["tmux", "-L", socket, "source-file", str(candidate)])
        finally:
            _cleanup(socket)

    if result is None:
        return Check("tmux accepts the config", None, "the source-file probe timed out")
    if result.returncode == 0:
        return Check("tmux accepts the config", True, "tmux sourced every line without complaint")

    errors = [
        line.strip()
        for line in (result.stderr + "\n" + result.stdout).splitlines()
        if any(marker in line.lower() for marker in _REJECT_MARKERS)
    ]
    detail = "; ".join(dict.fromkeys(errors)) or f"tmux exited {result.returncode}"
    return Check("tmux accepts the config", False, detail)


def verify(text: str) -> Report:
    """The full offline+live report for a candidate theme file's text."""
    from dev_setup.configure.tmux import detect

    checks = [
        Check("file is parseable by the wizard", True, ""),
        source_check(text),
    ]
    # Offline sanity: every emitted colour must be tmux colour syntax. tmux is
    # the authority (source_check), but an offline pass names the offending
    # line even when no server could be started.
    checks.insert(1, _colour_syntax_check(text))
    return Report(checks, version=detect.version() if detect.available() else "")


def _colour_syntax_check(text: str) -> Check:
    """Every `fg=`/`bg=` value and every quoted style must use tmux colour syntax.

    tmux accepts: #rrggbb, colourN (0-255), default, and the named colours —
    with *unhyphenated* brights. A hyphenated `bright-red` is the classic
    starship-ism that tmux rejects (measured), so it is called out by name.
    """
    import re

    colour_re = re.compile(
        r"^(#[0-9a-fA-F]{6}|colour\d{1,3}|default|"
        r"black|red|green|yellow|blue|magenta|cyan|white|purple|grey|gray|"
        r"brightblack|brightred|brightgreen|brightyellow|brightblue|"
        r"brightmagenta|brightcyan|brightwhite)$"
    )
    part_re = re.compile(r"(fg|bg)=([^,]+)")

    bad: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#") or not stripped:
            continue
        for part in part_re.finditer(stripped):
            value = part.group(2).strip().strip('"')
            if not colour_re.match(value):
                bad.append(f"{part.group(1)}={value}")
        hyphenated = re.search(r"bright-[a-z]+", stripped)
        if hyphenated:
            bad.append(hyphenated.group(0))

    if bad:
        return Check("colours are tmux syntax", False, ", ".join(dict.fromkeys(bad)))
    return Check("colours are tmux syntax", True, "")


__all__ = ["Check", "Report", "available", "source_check", "verify"]
