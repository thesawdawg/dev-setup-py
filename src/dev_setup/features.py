"""The add-on registry: which commands are optional, and whether they are on.

Core (catalog, install, doctor, configure, …) is always available. The add-ons
below are gated behind `devstuff features <key> on|off` (spec:
docs/specs/addons/). Gating happens at command lookup in `cli.FeatureGroup`,
never at module level, so add-on modules stay importable libraries — enabling
`agent` is not required for `tui --chat` to reach agent code (spec Q-4).
"""

from __future__ import annotations

from dataclasses import dataclass

from dev_setup import settings


@dataclass(frozen=True)
class Addon:
    key: str
    label: str
    description: str


# Descriptions mirror the `print_help()` table so the two surfaces agree.
ADDONS: tuple[Addon, ...] = (
    Addon("agent", "agent", "Chat with the devstuff assistant"),
    Addon("mcp", "mcp", "MCP (stdio + HTTP) and OpenAPI tool server"),
    Addon("tui", "tui", "Tool workspace, local chat, or browser"),
    Addon("skills", "skills", "Append GitHub skills to claude/codex/pi"),
    Addon("links", "links", "Browse, search, and open tool links"),
)


def addon_keys() -> list[str]:
    """Every add-on key, in registry order."""
    return [addon.key for addon in ADDONS]


def get(key: str) -> Addon | None:
    """The add-on with this key, or None if the key is unknown."""
    return next((addon for addon in ADDONS if addon.key == key), None)


def enabled(key: str) -> bool:
    """Whether an add-on is currently enabled."""
    return settings.feature_enabled(key)


def set_enabled(key: str, value: bool) -> bool:
    """Persist an add-on's enabled state; returns the new value."""
    return settings.feature_setting(key, value)


def statuses() -> list[tuple[Addon, bool]]:
    """Every add-on paired with its current enabled state, registry order."""
    return [(addon, enabled(addon.key)) for addon in ADDONS]
