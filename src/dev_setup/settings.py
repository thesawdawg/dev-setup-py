"""Per-user installer preferences shared by all command entry points."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import yaml

from dev_setup.catalog import CONFIG_DIR

SETTINGS_PATH = CONFIG_DIR / "settings.yaml"
TERMINAL_ENV = "DEVSTUFF_TERMINAL_INPUT"


def _load() -> dict:
    try:
        data = yaml.safe_load(SETTINGS_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("terminal_input", False), bool):
        raise ValueError("Expected a YAML mapping with a boolean terminal_input setting.")
    return data


def terminal_input_requested() -> bool:
    if TERMINAL_ENV in os.environ:
        return os.environ[TERMINAL_ENV] == "1"
    try:
        return _load().get("terminal_input", False)
    except (OSError, ValueError, yaml.YAMLError):
        # An unreadable preference must never grant access to the terminal.
        return False


def terminal_input_setting(value: bool | None = None) -> bool:
    """Read or atomically change the saved preference, ignoring env overrides."""
    data = _load()
    if value is not None:
        data["terminal_input"] = value
        SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=SETTINGS_PATH.parent, delete=False
        ) as tmp:
            path = Path(tmp.name)
            try:
                yaml.safe_dump(data, tmp, sort_keys=False)
                tmp.flush()
                path.replace(SETTINGS_PATH)
            finally:
                path.unlink(missing_ok=True)
    return data.get("terminal_input", False)
