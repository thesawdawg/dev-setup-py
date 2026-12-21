"""Tests for the tmux configurator.

The live-tmux tests here are real: they start throwaway `-L` servers and
`source-file` the rendered output, exactly like validate.py does at save time.
They skip when tmux is not installed. Everything else is pure: model invariants,
render round-trips, source-block splicing, and the wizard flow with scripted
prompts.
"""

from __future__ import annotations

import contextlib
import shutil

import pytest

from dev_setup import configure
from dev_setup.configure.tmux import detect, preview, render, validate, wizard
from dev_setup.configure.tmux.model import (
    COLOR_ROLES,
    PALETTES,
    STYLE_ROLES,
    TmuxConfig,
)

HAS_TMUX = shutil.which("tmux") is not None
needs_tmux = pytest.mark.skipif(not HAS_TMUX, reason="tmux is not installed")


def cfg(**kwargs) -> TmuxConfig:
    return TmuxConfig(**kwargs)


def found(**kwargs) -> detect.Tmux:
    base = detect.Tmux(installed=True, version="3.6")
    for key, value in kwargs.items():
        setattr(base, key, value)
    # inspect() derives these; the helper must too, or suggest() sees nothing.
    base.existing_config = render.parse(base.theme_text) if base.theme_text else None
    base.sourced = render.SOURCE_MARKER_START in base.user_config_text
    base.user_config_exists = bool(base.user_config_text) or "user_config_path" in kwargs
    return base


# -- the model's own invariants -------------------------------------------------


def test_every_palette_defines_every_colour_role():
    for palette in PALETTES.values():
        assert set(palette.colors) == set(COLOR_ROLES), palette.key


def test_every_palette_colour_is_valid_tmux_syntax():
    """The trap this guards: starship writes `bright-black`, tmux rejects it —
    tmux wants `brightblack`. A hyphenated bright anywhere in a palette would
    render a config tmux refuses to load."""
    import re

    colour_re = re.compile(
        r"^(#[0-9a-fA-F]{6}|colour\d{1,3}|default|"
        r"black|red|green|yellow|blue|magenta|cyan|white|purple|grey|gray|"
        r"brightblack|brightred|brightgreen|brightyellow|brightblue|"
        r"brightmagenta|brightcyan|brightwhite)$"
    )
    for palette in PALETTES.values():
        for role, colour in palette.colors.items():
            assert colour_re.match(colour), f"{palette.key}.{role} = {colour!r}"


def test_palette_colours_match_the_starship_families():
    """The hex families are borrowed from starship's palettes so the prompt and
    the multiplexer can match; the borrowed values must not drift silently."""
    from dev_setup.configure.starship.model import PALETTES as STARSHIP

    for key in ("catppuccin_mocha", "nord", "gruvbox_dark", "tokyo_night", "dracula", "rose_pine"):
        star = STARSHIP[key].colors
        mine = PALETTES[key].colors
        assert mine["bar_bg"] == star["bar_text"], key
        assert mine["accent"] == star["dir"], key
        assert mine["muted"] == star["muted"], key
        assert mine["warn"] == star["lang"], key


def test_every_style_role_names_a_real_tmux_option():
    """Measured against tmux 3.6 on 2026-12-10 with throwaway servers; this list
    is the record. If tmux renames one, validate.py's live check catches it."""
    expected = {
        "status-style", "window-status-style", "window-status-current-style",
        "pane-active-border-style", "pane-border-style", "message-style",
        "mode-style", "clock-mode-colour", "display-panes-active-colour",
        "display-panes-colour",
    }
    assert {role.option for role in STYLE_ROLES.values()} == expected


def test_style_templates_only_reference_known_roles():
    import re

    for role in STYLE_ROLES.values():
        for name in re.findall(r"\{(\w+)\}", role.template):
            assert name in COLOR_ROLES, f"{role.key} uses unknown role {name}"


# -- render: to_text -------------------------------------------------------------


def test_to_text_emits_one_quoted_set_per_style_role():
    text = render.to_text(cfg())
    for role in STYLE_ROLES.values():
        assert f'set -g {role.option} "' in text, role.option


def test_to_text_quotes_styles_because_they_contain_commas():
    text = render.to_text(cfg())
    assert 'set -g status-style "bg=#1e1e2e,fg=#cdd6f4"' in text


def test_to_text_qol_lines_appear_only_when_chosen():
    # Measured on tmux 3.6: the real defaults are mouse off, history-limit 2000,
    # base-index 0 — so `mouse on` (the model's default) is a real change.
    plain = render.to_text(cfg())
    assert "set -g mouse on" in plain
    assert "history-limit" not in plain
    assert "base-index" not in plain

    full = render.to_text(cfg(
        mouse=False, history_limit=50_000, base_index=True, renumber_windows=True,
        set_titles=True, focus_events=True, fast_escape=True,
    ))
    assert "set -g history-limit 50000" in full
    assert "set -g base-index 1" in full
    assert "set -g pane-base-index 1" in full
    assert "set -g renumber-windows on" in full
    assert "set -g set-titles on" in full
    assert "set -s focus-events on" in full
    assert "set -s escape-time 10" in full
    # mouse is always written (the file is the whole truth, not a diff).
    assert "set -g mouse off" in full


def test_color_overrides_replace_the_palette_value_everywhere():
    text = render.to_text(cfg(color_overrides={"accent": "#ff0000"}))
    assert 'set -g window-status-current-style "fg=#ff0000,bold"' in text
    assert 'set -g clock-mode-colour "#ff0000"' in text
    assert "#89b4fa" not in text  # the palette accent is gone entirely


# -- render: round-trip ----------------------------------------------------------


def test_parse_rebuilds_the_exact_config():
    original = cfg(
        palette="nord",
        color_overrides={"accent": "#ff0000", "muted": "brightblack"},
        mouse=False, history_limit=50_000, base_index=True, renumber_windows=True,
        set_titles=True, focus_events=True, fast_escape=True,
    )
    back = render.parse(render.to_text(original))
    assert back == original


def test_parse_rejects_a_file_the_wizard_did_not_write():
    assert render.parse("set -g mouse on\n") is None
    assert render.parse("") is None


def test_parse_of_a_hand_edited_generated_file_still_works():
    """The metadata comments survive hand edits to the settings below them."""
    text = render.to_text(cfg(palette="dracula"))
    text += "\n# a comment I added\nset -g mouse off\n"
    back = render.parse(text)
    assert back is not None and back.palette == "dracula" and back.mouse is False


# -- render: the source block ----------------------------------------------------


def test_source_block_uses_an_absolute_path():
    """Measured: tmux's source-file does not expand `~` (rc=1, "No such file
    or directory"), so the block must carry a resolved path."""
    block = render.source_block(__file__)
    assert "source-file " in block
    line = next(ln for ln in block.splitlines() if ln.startswith("source-file "))
    assert not line.startswith("source-file ~")
    assert line.split(maxsplit=1)[1].startswith("/")


def test_splice_source_appends_to_an_empty_and_a_populated_file():
    block = render.source_block(__file__)
    appended = render.splice_source("", block)
    assert appended == block + "\n" or appended.strip() == block.strip()

    original = "set -g mouse on\n"
    result = render.splice_source(original, block)
    assert result.startswith("set -g mouse on\n")
    assert render.SOURCE_MARKER_START in result


def test_splice_source_replaces_in_place_and_is_idempotent():
    block = render.source_block(__file__)
    once = render.splice_source("set -g mouse on\n", block)
    twice = render.splice_source(once, block)
    assert twice.count(render.SOURCE_MARKER_START) == 1
    assert "set -g mouse on" in twice


def test_splice_source_preserves_content_after_an_existing_block():
    old = render.source_block(__file__).replace("devstuff-theme.conf", "old-theme.conf")
    text = f"set -g mouse on\n\n{old}\n\nset -g history-limit 9999\n"
    new_block = render.source_block(__file__)
    result = render.splice_source(text, new_block)
    assert "set -g mouse on" in result
    assert "set -g history-limit 9999" in result
    assert "old-theme.conf" not in result
    assert result.index("set -g mouse on") < result.index(render.SOURCE_MARKER_START)
    assert result.index(render.SOURCE_MARKER_END) < result.index("set -g history-limit 9999")


# -- detect ----------------------------------------------------------------------


def test_theme_file_follows_xdg_config_home(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert detect.theme_file() == tmp_path / "tmux" / "devstuff-theme.conf"


def test_user_config_file_prefers_the_xdg_one(monkeypatch, tmp_path):
    """Measured: when both exist, tmux sources home first and XDG last, so the
    wizard's block must go at the end of the XDG file to win."""
    home = tmp_path / "home"
    home.mkdir()
    (home / ".tmux.conf").write_text("set -g mouse on\n")
    xdg = tmp_path / "xdg" / "tmux"
    xdg.mkdir(parents=True)
    (xdg / "tmux.conf").write_text("set -g mouse off\n")
    monkeypatch.setattr(detect.Path, "home", classmethod(lambda cls: home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert detect.user_config_file() == xdg / "tmux.conf"


def test_user_config_file_falls_back_to_home(monkeypatch, tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(detect.Path, "home", classmethod(lambda cls: home))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    assert detect.user_config_file() == home / ".tmux.conf"  # created on save


def test_suggest_starts_from_an_existing_wizard_theme(tmp_path):
    theme = tmp_path / "devstuff-theme.conf"
    theme.write_text(render.to_text(cfg(palette="nord")))
    f = found(theme_path=theme, theme_text=theme.read_text())
    suggested = detect.suggest(f)
    assert suggested.palette == "nord"
    # target stays None: save() reads it as "--output mode".
    assert suggested.target is None


def test_suggest_falls_back_to_defaults_for_a_foreign_theme(tmp_path):
    theme = tmp_path / "devstuff-theme.conf"
    theme.write_text("# hand written\nset -g mouse on\n")
    f = found(theme_path=theme, theme_text=theme.read_text())
    suggested = detect.suggest(f)
    assert suggested.palette == "catppuccin_mocha"
    assert suggested.target is None


# -- validate (offline parts) ------------------------------------------------------


def test_colour_syntax_check_passes_a_rendered_config():
    check = validate._colour_syntax_check(render.to_text(cfg()))
    assert check.ok is True


def test_colour_syntax_check_catches_a_hyphenated_bright():
    text = 'set -g status-style "fg=bright-blue"\n'
    check = validate._colour_syntax_check(text)
    assert check.ok is False
    assert "bright-blue" in check.detail


def test_colour_syntax_check_catches_garbage():
    check = validate._colour_syntax_check('set -g status-style "fg=notacolor"\n')
    assert check.ok is False


# -- validate (live parts — real tmux, throwaway servers) ---------------------------


@needs_tmux
def test_source_check_accepts_the_rendered_config():
    report = validate.verify(render.to_text(cfg()))
    live = next(c for c in report.checks if c.name == "tmux accepts the config")
    assert live.ok is True, live.detail


@needs_tmux
def test_source_check_rejects_a_bad_style_with_tmuxs_own_message():
    text = render.to_text(cfg()) + '\nset -g status-style "bg=bogus"\n'
    result = validate.source_check(text)
    assert result.ok is False
    assert "invalid style" in result.detail


@needs_tmux
def test_source_check_rejects_a_bad_colour_name():
    result = validate.source_check("set -g clock-mode-colour notacolor\n")
    assert result.ok is False


@needs_tmux
def test_source_check_accepts_every_palette():
    for key in PALETTES:
        result = validate.source_check(render.to_text(cfg(palette=key)))
        assert result.ok is True, f"{key}: {result.detail}"


@needs_tmux
def test_source_check_runs_repeatedly_in_one_process():
    """Regression: kill-server leaves the socket file behind, and restarting on
    the same socket name fails with "server exited unexpectedly" (measured on
    tmux 3.6). The socket name is now unique per call."""
    for _ in range(3):
        result = validate.source_check("set -g mouse on\n")
        assert result.ok is True, result.detail


# -- preview ------------------------------------------------------------------------


def test_to_rich_translates_tmux_colours_to_rich():
    assert preview.to_rich("#89b4fa") == "#89b4fa"
    assert preview.to_rich("brightblack") == "bright_black"
    assert preview.to_rich("colour196") == "color(196)"
    assert preview.to_rich("default") == "default"
    assert preview.to_rich("grey") == "gray"


def test_render_produces_lines_for_every_palette():
    from rich.console import Console

    con = Console(force_terminal=False, width=80)
    for key in PALETTES:
        lines = preview.render(cfg(palette=key))
        assert lines
        with con.capture() as captured:
            for line in lines:
                con.print(line)
        assert captured.get()


# -- the wizard flow ------------------------------------------------------------------


class FakePrompts:
    """Scripts the ui.* calls the wizard makes, in order."""

    def __init__(self, monkeypatch, *, selects=None, checkboxes=None, confirms=None, texts=None):
        self.selects = list(selects or [])
        self.checkboxes = list(checkboxes or [])
        self.confirms = list(confirms or [])
        self.texts = list(texts or [])
        monkeypatch.setattr(wizard.ui, "select", self._select)
        monkeypatch.setattr(wizard.ui, "checkbox", self._checkbox)
        monkeypatch.setattr(wizard.ui, "confirm", self._confirm)
        monkeypatch.setattr(wizard.ui, "text_input", self._text)
        monkeypatch.setattr(wizard.ui, "code_block", lambda *a, **k: None)
        for name in ("section", "dim", "info", "success", "warn", "error"):
            monkeypatch.setattr(wizard.ui, name, lambda *a, **k: None)
        monkeypatch.setattr(wizard.ui, "spinner", lambda *a, **k: contextlib.nullcontext())
        monkeypatch.setattr(wizard.ui.console, "print", lambda *a, **k: None)

    def _select(self, prompt, choices, default=None):
        return self.selects.pop(0) if self.selects else ""

    def _checkbox(self, prompt, choices, **kwargs):
        return self.checkboxes.pop(0) if self.checkboxes else []

    def _confirm(self, prompt, default=False):
        return self.confirms.pop(0) if self.confirms else default

    def _text(self, prompt, default="", required=False):
        return self.texts.pop(0) if self.texts else default


def test_wizard_saves_theme_and_source_block(tmp_path, monkeypatch):
    theme = tmp_path / "tmux" / "devstuff-theme.conf"
    user = tmp_path / ".tmux.conf"
    monkeypatch.setattr(detect, "inspect", lambda: found(
        theme_path=theme, user_config_path=user,
        theme_text="", user_config_text="",
    ))
    # tmux available so the save-time check runs for real is optional; force the
    # offline-friendly path deterministically by stubbing verify.
    monkeypatch.setattr(
        wizard.validate, "verify",
        lambda text: validate.Report([validate.Check("stub", True, "")], "3.6"),
    )
    FakePrompts(
        monkeypatch,
        selects=["nord", "10000", "save"],  # palette, history, review menu
        checkboxes=[["mouse"]],
        confirms=[False],  # "Change an individual colour?"
    )
    result = wizard.run()

    assert result is not None
    assert result.palette == "nord"
    assert result.history_limit == 10_000
    assert theme.exists()
    text = theme.read_text()
    assert "set -g status-style" in text
    assert user.exists()
    assert str(theme) in user.read_text()  # absolute path, source-file line


def test_wizard_output_target_does_not_touch_the_user_config(tmp_path, monkeypatch):
    theme = tmp_path / "out" / "theme.conf"
    user = tmp_path / ".tmux.conf"
    user.write_text("set -g mouse on\n")
    monkeypatch.setattr(detect, "inspect", lambda: found(
        theme_path=tmp_path / "tmux" / "devstuff-theme.conf", user_config_path=user,
        theme_text="", user_config_text=user.read_text(),
    ))
    monkeypatch.setattr(
        wizard.validate, "verify",
        lambda text: validate.Report([validate.Check("stub", True, "")], "3.6"),
    )
    FakePrompts(
        monkeypatch,
        selects=["catppuccin_mocha", "default", "save"],
        checkboxes=[],
        confirms=[False],  # "Change an individual colour?"
    )
    result = wizard.run(target=theme)
    assert result is not None
    assert theme.exists()
    # --output writes the theme only; the real config is untouched.
    assert user.read_text() == "set -g mouse on\n"


def test_wizard_cancel_writes_nothing(tmp_path, monkeypatch):
    theme = tmp_path / "tmux" / "devstuff-theme.conf"
    monkeypatch.setattr(detect, "inspect", lambda: found(
        theme_path=theme, user_config_path=tmp_path / ".tmux.conf",
        theme_text="", user_config_text="",
    ))
    FakePrompts(monkeypatch,
                selects=["catppuccin_mocha", "default", "cancel"],
                checkboxes=[], confirms=[False])
    assert wizard.run() is None
    assert not theme.exists()


def test_wizard_refuses_to_silently_replace_a_hand_written_theme(tmp_path, monkeypatch):
    theme = tmp_path / "devstuff-theme.conf"
    theme.write_text("# hand written\nset -g mouse on\n")
    monkeypatch.setattr(detect, "inspect", lambda: found(
        theme_path=theme, user_config_path=tmp_path / ".tmux.conf",
        theme_text=theme.read_text(), user_config_text="",
    ))
    monkeypatch.setattr(
        wizard.validate, "verify",
        lambda text: validate.Report([validate.Check("stub", True, "")], "3.6"),
    )
    FakePrompts(
        monkeypatch,
        selects=["catppuccin_mocha", "default", "save"],
        checkboxes=[],
        confirms=[False],  # colour change? no; overwrite guard defaults False
    )
    # The first confirm is "Change an individual colour?"; the second is the
    # overwrite guard. Both False => cancel at the guard.
    assert wizard.run() is None
    assert theme.read_text().startswith("# hand written")


def test_wizard_backs_up_a_foreign_theme_before_replacing_it(tmp_path, monkeypatch):
    theme = tmp_path / "devstuff-theme.conf"
    theme.write_text("# hand written\nset -g mouse on\n")
    monkeypatch.setattr(detect, "inspect", lambda: found(
        theme_path=theme, user_config_path=tmp_path / ".tmux.conf",
        theme_text=theme.read_text(), user_config_text="",
    ))
    monkeypatch.setattr(
        wizard.validate, "verify",
        lambda text: validate.Report([validate.Check("stub", True, "")], "3.6"),
    )
    FakePrompts(
        monkeypatch,
        selects=["catppuccin_mocha", "default", "save"],
        checkboxes=[],
        confirms=[False, True],  # no colour change; yes, overwrite
    )
    result = wizard.run()
    assert result is not None
    assert theme.read_text().startswith(render.GENERATED_HEADER)
    backups = list(tmp_path.glob("devstuff-theme.conf.bak.*"))
    assert len(backups) == 1
    assert backups[0].read_text() == "# hand written\nset -g mouse on\n"


def test_wizard_stops_when_the_check_fails_and_the_user_declines(tmp_path, monkeypatch):
    theme = tmp_path / "tmux" / "devstuff-theme.conf"
    monkeypatch.setattr(detect, "inspect", lambda: found(
        theme_path=theme, user_config_path=tmp_path / ".tmux.conf",
        theme_text="", user_config_text="",
    ))
    monkeypatch.setattr(
        wizard.validate, "verify",
        lambda text: validate.Report([validate.Check("stub", False, "broken")], "3.6"),
    )
    FakePrompts(monkeypatch,
                selects=["catppuccin_mocha", "default", "save"],
                checkboxes=[], confirms=[False, False])
    assert wizard.run() is None
    assert not theme.exists()


# -- the registry ---------------------------------------------------------------------


def test_tmux_configurator_is_registered():
    spec = configure.get("tmux")
    assert spec is not None and spec.key == "tmux"
    assert configure.has("tmux")


def test_configurator_module_honours_the_contract():
    module = configure.get("tmux").load()
    assert callable(module.run) and callable(module.config_path)
    from dev_setup import registry

    assert registry.exists("tmux")


def test_report_identifies_symlink_target(tmp_path, monkeypatch):
    target = tmp_path / "managed.conf"
    target.write_text("# managed\n")
    link = tmp_path / "tmux.conf"
    link.symlink_to(target)
    warnings = []
    monkeypatch.setattr(wizard.ui, "warn", warnings.append)
    wizard._report(detect.Tmux(installed=True, user_config_path=link))
    assert any(str(target) in message for message in warnings)
