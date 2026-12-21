"""Core/add-on gating: the features command, lookup-time gating, migration.

Spec: docs/specs/addons/ — FR-1…FR-7, Q-3 (migration), Q-4 (interdependency).
"""

from __future__ import annotations

import pytest
import yaml
from click.testing import CliRunner

from dev_setup import doctor, features, settings
from dev_setup.cli import cli

ADDON_KEYS = features.addon_keys()


@pytest.fixture
def path(tmp_path, monkeypatch):
    """Isolate the settings file; also drops the terminal-input env override."""
    file = tmp_path / "devstuff" / "settings.yaml"
    monkeypatch.setattr(settings, "SETTINGS_PATH", file)
    monkeypatch.delenv(settings.TERMINAL_ENV, raising=False)
    return file


def run(*args):
    return CliRunner().invoke(cli, args)


def stubbed(name: str) -> bool:
    """True when `name` resolves to a disabled add-on's stub, not its command."""
    cmd = cli.get_command(None, name)
    return cmd is not None and cmd.hidden


# ─── defaults and migration (FR-4, Q-3) ───────────────────────────────────────


def test_fresh_install_addons_off(path):
    assert not path.exists()
    assert all(not features.enabled(key) for key in ADDON_KEYS)
    assert all(stubbed(key) for key in ADDON_KEYS)


def test_existing_settings_migrate_addons_on(path):
    path.parent.mkdir()
    path.write_text("terminal_input: true\n")
    assert all(features.enabled(key) for key in ADDON_KEYS)
    assert not any(stubbed(key) for key in ADDON_KEYS)


def test_invalid_features_fail_closed(path):
    path.parent.mkdir()
    path.write_text("features: [1, 2]\n")
    assert all(not features.enabled(key) for key in ADDON_KEYS)
    path.write_text("features:\n  agent: 'yes'\n")
    assert all(not features.enabled(key) for key in ADDON_KEYS)


# ─── the features command (FR-1) ──────────────────────────────────────────────


def test_features_lists_every_addon_with_state(path):
    result = run("features")
    assert result.exit_code == 0
    for key in ADDON_KEYS:
        assert key in result.output
    assert "off" in result.output  # fresh install: everything is off


def test_toggle_roundtrip_persists(path):
    assert run("features", "agent", "on").exit_code == 0
    assert features.enabled("agent")
    assert not any(features.enabled(k) for k in ADDON_KEYS if k != "agent")
    saved = yaml.safe_load(path.read_text())
    assert saved["features"] == {
        "agent": True, "mcp": False, "tui": False, "skills": False, "links": False,
    }
    assert run("features", "agent", "off").exit_code == 0
    assert not features.enabled("agent")


def test_first_write_migrates_remaining_defaults(path):
    # No file yet => migration default is off for every other add-on.
    assert run("features", "mcp", "on").exit_code == 0
    saved = yaml.safe_load(path.read_text())
    assert saved["features"] == {
        "agent": False, "mcp": True, "tui": False, "skills": False, "links": False,
    }


def test_unknown_addon_and_bad_arguments(path):
    result = run("features", "bogus", "on")
    assert result.exit_code == 2
    assert "Unknown add-on" in result.output
    assert run("features", "agent").exit_code == 2       # no on/off value
    assert run("features", "on").exit_code == 2          # 'on' read as a key
    assert run("features", "agent", "maybe").exit_code == 2


# ─── lookup-time gating (FR-2, FR-3, D-3) ─────────────────────────────────────


def test_features_command_is_always_core(path):
    assert "features" in cli.list_commands(None)


def test_disabled_addons_hidden_from_help_but_resolvable(path):
    assert "agent" not in cli.list_commands(None)
    result = run("agent")
    assert result.exit_code == 1
    assert "devstuff features agent on" in result.output
    # The link alias is gated with its add-on, under both names.
    assert "link" not in cli.list_commands(None)
    assert "devstuff features links on" in run("link").output


def test_enabling_addon_takes_effect_immediately(path):
    run("features", "agent", "on")
    assert "agent" in cli.list_commands(None)
    assert not stubbed("agent")


def test_tui_chat_does_not_need_the_agent_command(path):
    # Q-4: gating hides commands, not modules. tui on with agent off:
    run("features", "tui", "on")
    assert "tui" in cli.list_commands(None)
    assert "agent" not in cli.list_commands(None)
    assert stubbed("agent")


# ─── help output (FR-2) ───────────────────────────────────────────────────────


def test_help_output_gates_addon_rows_and_examples(path):
    # Normalise: the 80-column console wraps table cells mid-phrase.
    fresh = " ".join(run().output.split())
    assert "(off — devstuff features agent on)" in fresh   # row dimmed with a hint
    assert "devstuff agent --setup" not in fresh           # dead-end example dropped

    path.parent.mkdir()
    path.write_text("terminal_input: true\n")
    migrated = " ".join(run().output.split())
    assert "(off — devstuff features agent on)" not in migrated
    assert "devstuff agent --setup" in migrated


# ─── doctor (FR-6) ────────────────────────────────────────────────────────────


def test_doctor_skips_disabled_addon_checks(path):
    names_off = {r.name for r in doctor.run_all_checks()}
    assert "bundled-links-catalog" not in names_off
    assert "bundled-agent-catalog" not in names_off

    run("features", "links", "on")
    run("features", "agent", "on")
    names_on = {r.name for r in doctor.run_all_checks()}
    assert "bundled-links-catalog" in names_on
    assert "bundled-agent-catalog" in names_on
    # Core checks are unaffected by the flags.
    assert "python-version" in names_on and "python-version" in names_off


def test_corrupt_settings_file_fails_with_a_path(path):
    path.parent.mkdir()
    path.write_text("features: [broken]\n")
    result = run("features", "agent", "on")
    assert result.exit_code == 1
    assert str(path) in result.output
    assert "Traceback" not in result.output
