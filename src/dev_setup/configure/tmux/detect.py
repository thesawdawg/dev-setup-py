"""Ask the installed tmux about itself, and find every file the wizard touches.

Three things were measured against tmux 3.6 rather than recalled (see
docs/specs/tmux-config/):

- **Which files tmux loads.** It sources ``~/.tmux.conf`` *and*
  ``$XDG_CONFIG_HOME/tmux/tmux.conf`` when both exist — home first, XDG last,
  so the XDG file wins conflicts. The wizard's source block therefore goes at
  the end of the XDG file when it exists, else ``~/.tmux.conf`` (created when
  neither exists). Appending to the last-loaded file is what makes the theme
  survive whatever the user's own config sets.
- **`source-file` does not expand `~`.** The generated block must carry an
  absolute path.
- **What tmux rejects.** Style values are validated by tmux itself in
  :mod:`validate` (a throwaway server + ``source-file``), because passing a
  config with ``-f`` to ``tmux new-session`` swallows syntax errors silently.

The theme file location follows the XDG convention: ``$XDG_CONFIG_HOME/tmux/``
(defaulting to ``~/.config/tmux/``), named ``devstuff-theme.conf``.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from dev_setup.configure.tmux import render
from dev_setup.configure.tmux.model import TmuxConfig

TIMEOUT = 10


def _run(cmd: list[str]) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def available() -> bool:
    return shutil.which("tmux") is not None


def version() -> str:
    """`tmux -V` prints e.g. "tmux 3.6"; the leading word is dropped."""
    result = _run(["tmux", "-V"])
    if result is None or result.returncode != 0:
        return ""
    parts = result.stdout.strip().split()
    return parts[1] if len(parts) > 1 else ""


def xdg_config_home() -> Path:
    raw = os.environ.get("XDG_CONFIG_HOME", "").strip()
    if raw:
        return Path(raw).expanduser()
    return Path.home() / ".config"


def theme_file() -> Path:
    """Where the generated theme lives: $XDG_CONFIG_HOME/tmux/devstuff-theme.conf."""
    return xdg_config_home() / "tmux" / "devstuff-theme.conf"


def user_config_file() -> Path:
    """The user's config file the source block is appended to.

    Measured: when both exist tmux loads home first and XDG last, so appending
    to the XDG file is what makes the theme win. When only home exists, that
    is the target; when neither exists, ``~/.tmux.conf`` is created (the more
    discoverable of the two for a first-time tmux user).
    """
    xdg = xdg_config_home() / "tmux" / "tmux.conf"
    home = Path.home() / ".tmux.conf"
    if xdg.exists():
        return xdg
    if home.exists():
        return home
    return home


@dataclass
class Tmux:
    installed: bool = False
    version: str = ""
    theme_path: Path = field(default_factory=theme_file)
    user_config_path: Path = field(default_factory=user_config_file)

    theme_text: str = ""
    # Whether the existing theme file was written by this wizard (parseable).
    existing_config: TmuxConfig | None = None
    # Whether the user's config already carries our source block.
    sourced: bool = False
    # Whether the user's config exists at all (False => we would create it).
    user_config_exists: bool = False
    user_config_text: str = ""


def inspect() -> Tmux:
    found = Tmux(installed=available())
    if found.installed:
        found.version = version()

    try:
        found.theme_text = found.theme_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        found.theme_text = ""
    if found.theme_text:
        found.existing_config = render.parse(found.theme_text)

    try:
        found.user_config_text = found.user_config_path.read_text(
            encoding="utf-8", errors="replace"
        )
        found.user_config_exists = True
    except OSError:
        found.user_config_text = ""
        found.user_config_exists = False
    found.sourced = render.SOURCE_MARKER_START in found.user_config_text
    return found


def suggest(found: Tmux) -> TmuxConfig:
    """An existing wizard-written theme is the starting point; else defaults.

    `target` is deliberately left None here: save() reads it as "--output mode"
    (write the theme only, never touch the user's config), and the real theme
    path comes from found.theme_path at save time.
    """
    if found.existing_config is not None:
        return found.existing_config
    return TmuxConfig()


__all__ = [
    "Tmux",
    "available",
    "inspect",
    "suggest",
    "theme_file",
    "user_config_file",
    "version",
    "xdg_config_home",
]
