"""Per-user installer preferences shared by all command entry points."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import yaml

from dev_setup.catalog import CONFIG_DIR

SETTINGS_PATH = CONFIG_DIR / "settings.yaml"
TERMINAL_ENV = "DEVSTUFF_TERMINAL_INPUT"
FEATURES_KEY = "features"


def _load() -> dict:
    try:
        data = yaml.safe_load(SETTINGS_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("terminal_input", False), bool):
        raise ValueError("Expected a YAML mapping with a boolean terminal_input setting.")
    features = data.get(FEATURES_KEY)
    if features is not None and (
        not isinstance(features, dict)
        or not all(isinstance(value, bool) for value in features.values())
    ):
        raise ValueError("Expected 'features' to be a YAML mapping of booleans.")
    return data


def _save(data: dict) -> None:
    """Atomically replace settings.yaml, preserving key order."""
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


def _migrate_addon_defaults(data: dict) -> dict:
    """Persist the add-on default set on the first write that lacks one.

    Spec Q-3 (answered 2026-12-21): a settings file that predates the feature
    migrates add-ons ON, so nothing changes for existing users; a fresh
    install (no file yet) gets them OFF.
    """
    from dev_setup.features import addon_keys  # local: features imports settings

    if FEATURES_KEY not in data:
        data[FEATURES_KEY] = {key: SETTINGS_PATH.exists() for key in addon_keys()}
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
        _migrate_addon_defaults(data)
        _save(data)
    return data.get("terminal_input", False)


def feature_enabled(key: str) -> bool:
    """Whether an add-on is enabled.

    With no explicit choice recorded, an existing settings file migrates
    add-ons on and a fresh install gets them off (spec FR-4 / Q-3). A
    recorded `features` block with the key missing means off: the block is
    then an explicit user choice.
    """
    try:
        data = _load()
    except (OSError, ValueError, yaml.YAMLError):
        # An unreadable file must never silently enable an add-on.
        return False
    features = data.get(FEATURES_KEY)
    if isinstance(features, dict):
        return features.get(key, False) is True
    return SETTINGS_PATH.exists()


def feature_setting(key: str, value: bool) -> bool:
    """Record an add-on's enabled state, migrating defaults first if needed."""
    data = _load()
    _migrate_addon_defaults(data)
    data[FEATURES_KEY][key] = value
    _save(data)
    return value
