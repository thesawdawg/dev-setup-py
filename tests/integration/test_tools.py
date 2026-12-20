"""
Integration tests: verify each builtin tool installs successfully in a clean environment.

Run inside the devstuff-ci Docker image (see dev/Dockerfile.ci) or any fresh Ubuntu system
with sudo access:

    pytest tests/integration/ -m integration -v
"""
from __future__ import annotations

import shutil

import pytest

from dev_setup import generic, registry

# Extra executables a tool must put on PATH beyond its own check_cmd.
#
# `uv tool install` only exposes console scripts of the *requested* package, and the
# `ansible` distribution declares none — every real entry point belongs to its
# ansible-core dependency. So a broken install still yields an `ansible` binary via
# some other route while ansible-playbook and friends are missing, and a check_cmd-only
# assertion passes. Name them explicitly.
_EXTRA_EXECUTABLES: dict[str, tuple[str, ...]] = {
    "ansible": ("ansible-playbook", "ansible-galaxy", "ansible-vault", "ansible-doc"),
    "ansible-vault": ("ansible-playbook",),
    # check_cmd already requires both binaries; keep socat as a belt-and-braces
    # assertion that the container really has it.
    "bubblewrap": ("socat",),
}

# Tools excluded from automated CI testing — with explicit reasons
_SKIP: dict[str, str] = {
    "docker": "requires privileged Docker-in-Docker; cannot run reliably inside a container",
    "ollama": "install script registers a systemd service that cannot start without systemd",
}


def _builtin_tools():
    registry.init()
    return [t for t in registry.all_tools() if t.builtin and t.key not in _SKIP]


def _install_requires(tool) -> None:
    """Install the tool's whole requires closure, deepest first.

    Direct requires aren't enough: ansible-vault needs ansible, which needs uv.
    """
    for key in registry.missing_requires(tool):
        dep = registry.get(key)
        if dep is None:
            pytest.fail(f"{tool.key} requires {key!r}, which is not in the catalog")
        if not dep.is_installed():  # an earlier dep may have brought it in
            dep.install()
            generic.forget_probes()


@pytest.mark.integration
@pytest.mark.parametrize("tool", _builtin_tools(), ids=lambda t: t.key)
def test_install(tool):
    """Each builtin tool must install and report is_installed() == True afterwards."""
    if tool.is_installed():
        pytest.skip(f"{tool.key} is already present in this environment")

    # Satisfy declared inter-tool dependencies before attempting the install
    _install_requires(tool)

    # A dependency can supply the requested binary (ansible includes ansible-vault).
    # Still check the expected executables in that case.
    if not tool.is_installed():
        tool.install()

    assert tool.is_installed(), (
        f"{tool.name} ({tool.key}): install() completed without raising "
        "but is_installed() still returns False"
    )

    for exe in _EXTRA_EXECUTABLES.get(tool.key, ()):
        assert shutil.which(exe), (
            f"{tool.name} ({tool.key}): installed, but {exe!r} is not on PATH"
        )
