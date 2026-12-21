"""Shared test fixtures.

`migrated_settings` emulates an *existing, migrated* install: every add-on
enabled. The suite predates the core/add-on split (docs/specs/addons/), when
every command was always available; without this fixture the suite would run
as a fresh install with add-ons off and most commands would resolve to their
disabled stubs. Tests that exercise fresh-install or toggle behaviour
(test_features.py, test_terminal_input.py) re-point SETTINGS_PATH themselves
and win over this fixture.
"""

from __future__ import annotations

import pytest

from dev_setup import settings


@pytest.fixture(autouse=True)
def migrated_settings(tmp_path, monkeypatch):
    """Point settings.yaml at a migrated file with all add-ons enabled."""
    # A private directory: per-test fixtures (test_features, test_terminal_input)
    # reuse tmp_path/"devstuff" and assert on its absence or create it themselves.
    file = tmp_path / "suite" / "settings.yaml"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(
        "features:\n"
        "  agent: true\n"
        "  mcp: true\n"
        "  tui: true\n"
        "  skills: true\n"
        "  links: true\n"
    )
    monkeypatch.setattr(settings, "SETTINGS_PATH", file)
    return file
