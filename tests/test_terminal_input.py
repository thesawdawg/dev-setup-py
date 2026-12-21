import pytest
import yaml
from click.testing import CliRunner

from dev_setup import runner, settings
from dev_setup.cli import cli


@pytest.fixture
def path(tmp_path, monkeypatch):
    file = tmp_path / "devstuff" / "settings.yaml"
    monkeypatch.setattr(settings, "SETTINGS_PATH", file)
    monkeypatch.delenv(settings.TERMINAL_ENV, raising=False)
    monkeypatch.setattr(runner, "_isatty", lambda stream: True)
    return file


def config(*args):
    return CliRunner().invoke(cli, ["config", "terminal-input", *args])


def test_saved_preference_and_terminal_guards(path, monkeypatch):
    assert "saved): off" in config().output
    assert config("--path").output.strip() == str(path)
    assert not path.exists()
    assert not runner.passthrough_allowed()
    assert config("on").exit_code == 0
    # First write migrates the add-on defaults: no file yet => add-ons off.
    assert yaml.safe_load(path.read_text()) == {
        "terminal_input": True,
        "features": {"agent": False, "mcp": False, "tui": False, "skills": False, "links": False},
    }
    assert runner.passthrough_allowed()
    with runner.machine_mode():
        assert not runner.passthrough_allowed()
    with monkeypatch.context() as m:
        m.setattr(runner, "_isatty", lambda stream: stream is runner.sys.stdin)
        assert not runner.passthrough_allowed()
    assert config("off").exit_code == 0
    assert not runner.passthrough_allowed()


@pytest.mark.parametrize("value,expected", [("1", True), ("0", False), ("", False)])
def test_environment_overrides_saved_setting(path, monkeypatch, value, expected):
    monkeypatch.setenv(settings.TERMINAL_ENV, value)
    result = config("off" if expected else "on")
    assert result.exit_code == 0
    assert "overrides" in result.output
    assert runner.passthrough_allowed() is expected
    monkeypatch.delenv(settings.TERMINAL_ENV)
    assert runner.passthrough_allowed() is not expected


@pytest.mark.parametrize("invalid", ["terminal_input: 'false'", "terminal_input: [", "[]"])
def test_invalid_preferences_fail_closed_and_are_preserved(path, invalid):
    path.parent.mkdir()
    path.write_text(invalid)
    assert not runner.passthrough_allowed()
    result = config("on")
    assert result.exit_code == 1
    assert str(path) in result.output
    assert path.read_text() == invalid


def test_update_preserves_other_preferences_and_rejects_bad_arguments(path):
    path.parent.mkdir()
    path.write_text("other: 12\n")
    assert config("on").exit_code == 0
    # An existing settings file migrates add-ons ON (spec Q-3).
    assert yaml.safe_load(path.read_text()) == {
        "other": 12,
        "terminal_input": True,
        "features": {"agent": True, "mcp": True, "tui": True, "skills": True, "links": True},
    }
    assert config("invalid").exit_code == 2
    assert config("off", "--path").exit_code == 2
    assert CliRunner().invoke(cli, ["config", "starship", "on"]).exit_code == 2
    assert runner.passthrough_allowed()
