"""The interactive `devstuff configure tmux` flow.

Same shape as the bat/btop wizards: a report, the questions, then a review loop
of swatch preview + menu until save. What is different is *where* the result
lands: tmux has no single config file the wizard owns, so the wizard writes a
generated theme file (`$XDG_CONFIG_HOME/tmux/devstuff-theme.conf`) and keeps one
marker'd `source-file` block in the user's own config — appended to whichever
file tmux loads **last** (measured: when both `~/.tmux.conf` and the XDG file
exist, tmux sources home first and XDG last, so the XDG file is the target;
`~/.tmux.conf` is created when neither exists). The user's config is never
otherwise touched, and removing the block plus the theme file undoes everything.

Nothing is written until Save. The save runs the real-binary check first
(validate.py — tmux's own `-f` loader swallows errors silently, so the check
uses `source-file` on a throwaway server), and a file that exists but was not
written by this wizard is shown as a diff and confirmed before replacement.
"""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

import questionary
from rich.markup import escape
from rich.style import Style
from rich.text import Text

from dev_setup import ui
from dev_setup.configure.tmux import detect, preview, render, validate
from dev_setup.configure.tmux.model import (
    COLOR_ROLES,
    ESCAPE_TIME,
    HISTORY_CHOICES,
    PALETTES,
    ROLE_LABELS,
    TmuxConfig,
)


def config_path() -> Path:
    """Where the generated theme lives — the file this wizard owns."""
    return detect.theme_file()


# ---------------------------------------------------------------------------
# Questions
# ---------------------------------------------------------------------------


def _select(prompt: str, choices: list, current: object) -> str:
    default = next((c for c in choices if getattr(c, "value", None) == current), None)
    return ui.select(prompt, choices, default=default) or str(current)


def _ask_palette(cfg: TmuxConfig) -> None:
    choices = [
        questionary.Choice(
            title=p.label, value=p.key, description=f"{p.description}  accent {p.colors['accent']}"
        )
        for p in PALETTES.values()
    ]
    previous = cfg.palette
    cfg.palette = _select("Colour palette:", choices, cfg.palette)
    if cfg.palette != previous:
        # A new palette resets overrides — they were chosen against the old one.
        cfg.color_overrides.clear()


def _ask_override(cfg: TmuxConfig) -> None:
    """Replace one palette role with a literal colour (starship-style)."""
    role = _select(
        "Which colour do you want to change?",
        [
            questionary.Choice(title=ROLE_LABELS[r], value=r, description=f"currently {cfg.color(r)}")
            for r in COLOR_ROLES
        ],
        "accent",
    )
    current = cfg.color(role)
    named = PALETTES[cfg.palette].colors[role]
    choices: list = [
        questionary.Choice(title=f"Palette value ({named})", value="__palette__"),
    ]
    for extra in ("default", "brightblack", "brightwhite", "colour196", "#ff5555", "#50fa7b", "#f9e2af"):
        choices.append(questionary.Choice(title=extra, value=extra))
    choices.append(questionary.Choice(title="Other… (type a tmux colour)", value="__custom__"))

    picked = _select(f"New value for {ROLE_LABELS[role].lower()}:", choices, "__palette__")
    if picked == "__palette__":
        cfg.color_overrides.pop(role, None)
        return
    if picked == "__custom__":
        picked = ui.text_input("tmux colour (#rrggbb, colourN, or a name):", default=current)
    if not picked:
        return
    cfg.color_overrides[role] = picked


def _ask_qol(cfg: TmuxConfig) -> None:
    """Quality-of-life toggles. Every value here was verified settable on tmux 3.6."""
    width = 34
    toggles = [
        ("mouse", f"{'Mouse support':<{width}}Scroll, select panes, resize with the mouse"),
        ("base_index", f"{'Windows start at 1':<{width}}base-index and pane-base-index 1"),
        ("renumber_windows", f"{'Renumber windows':<{width}}Close one and the rest shift up"),
        ("set_titles", f"{'Set terminal title':<{width}}set-titles for your terminal's tab bar"),
        ("focus_events", f"{'Focus events':<{width}}Apps like vim can react to focus (set -s)"),
        ("fast_escape", f"{'Faster Esc':<{width}}escape-time {ESCAPE_TIME}ms instead of 500 (set -s)"),
    ]
    chosen = {key for key, _label in toggles if getattr(cfg, key)}
    picked = ui.checkbox(
        "Quality of life:",
        choices=[
            questionary.Choice(title=label, value=key, checked=key in chosen)
            for key, label in toggles
        ],
        instruction="(Space toggle · Enter confirm)",
    )
    for key, _label in toggles:
        setattr(cfg, key, key in picked)

    # Values are strings so that "keep the default" (None) survives the select's
    # `or current` fallback in _select — a real None would be indistinguishable
    # from a cancelled prompt.
    limit = _select(
        "Scrollback history:",
        [
            questionary.Choice(title=label, value=str(value) if value is not None else "default")
            for value, label in HISTORY_CHOICES
        ],
        str(cfg.history_limit) if cfg.history_limit is not None else "default",
    )
    cfg.history_limit = int(limit) if limit.isdigit() else None


def _ask_look(cfg: TmuxConfig) -> None:
    """Palette, then optional per-role overrides."""
    _ask_palette(cfg)
    while ui.confirm("Change an individual colour?", default=False):
        _ask_override(cfg)


# ---------------------------------------------------------------------------
# Report and preview
# ---------------------------------------------------------------------------


def _report(found: detect.Tmux) -> None:
    if not found.installed:
        ui.warn("tmux is not installed — the wizard can still write a config,")
        ui.warn("but nothing will check it against the real binary.")
        ui.dim("  Install it with:  devstuff install tmux")
    else:
        ui.dim(f"tmux {found.version or '?'} · theme: {found.theme_path}")
    ui.dim(f"Your config: {found.user_config_path}"
          + ("" if found.user_config_exists else "  (does not exist yet — it will be created)"))
    if found.user_config_path.is_symlink():
        ui.warn(
            "Your config is a symlink. A normal save edits its target: "
            f"{escape(str(found.user_config_path.resolve(strict=False)))}"
        )
        ui.dim("  Use --output with a separate file to try the theme without editing that target.")
    if found.sourced:
        ui.dim("This wizard's source block is already in your config; saving updates it in place.")
    if found.existing_config is not None:
        ui.dim(f"Existing theme: {found.existing_config.palette_spec.label}"
              + (" (with overrides)" if found.existing_config.color_overrides else ""))
    elif found.theme_text:
        ui.warn(f"{found.theme_path} exists but was not written by this wizard — "
                "saving will replace it (you will see a diff and be asked).")


def _show_preview(cfg: TmuxConfig, found: detect.Tmux) -> None:
    ui.console.print()
    ui.console.print("  [dim]preview[/] [dim italic](swatches — the real look depends on your terminal)[/]")
    ui.console.print()
    width = min(ui.console.width - 6, 76)
    for line in preview.render(cfg, width=width):
        ui.console.print(Text("  ") + line, no_wrap=True, crop=True, overflow="ellipsis")
    ui.console.print()
    for label, colour in preview.swatch_rows(cfg):
        # Built as Text objects, not markup: a custom colour typed into the
        # wizard is user input and must never be interpreted as rich markup.
        line = Text("    ")
        try:
            style = Style(bgcolor=preview.to_rich(colour))
        except Exception:
            style = Style(bgcolor="bright_black")
        line.append("      ", style)
        line.append(f"  {label}: {colour}", style="dim")
        ui.console.print(line)
    ui.console.print()
    for label, value in render.summary(cfg):
        ui.console.print(f"  [bold]{escape(label)}:[/] {escape(value)}")
    for warning in cfg.warnings():
        ui.console.print()
        ui.warn(warning)
    if found.user_config_exists and not found.sourced:
        ui.console.print()
        ui.dim("  Saving appends a marked source block to your config; nothing else changes.")


def _run_check(cfg: TmuxConfig, text: str, *, quiet_when_ok: bool = False) -> bool:
    report = validate.verify(text)
    if report.ok and quiet_when_ok:
        ui.dim(f"  {sum(1 for c in report.checks if c.ok)} checks pass.")
        return True
    ui.console.print()
    if report.ran:
        ui.console.print(f"  [dim]checked with[/] [bold]tmux {report.version or 'unknown'}[/]")
    else:
        ui.console.print("  [dim]the real-binary check could not run (tmux unavailable).[/]")
    ui.console.print()
    for check in report.checks:
        mark = "[green]✔[/]" if check.ok else ("[dim]–[/]" if check.ok is None else "[red]✖[/]")
        ui.console.print(f"  {mark} {escape(check.name)}  [dim]{escape(check.detail)}[/]")
    ui.console.print()
    return report.ok


# ---------------------------------------------------------------------------
# Saving
# ---------------------------------------------------------------------------


def backup(path: Path) -> Path | None:
    if not path.exists():
        return None
    dest = path.with_name(f"{path.name}.bak.{datetime.now():%Y%m%d-%H%M%S}")
    shutil.copy2(path, dest)
    return dest


def _looks_generated(path: Path) -> bool:
    try:
        return path.read_text(errors="replace").lstrip().startswith(render.GENERATED_HEADER)
    except OSError:
        return False


def save(cfg: TmuxConfig, found: detect.Tmux, text: str) -> tuple[Path, Path | None]:
    """Write the theme file and (re)place the source block. Returns (theme, backup).

    With `--output` (cfg.target) only the theme file is written — the user's own
    config is left alone, the same way starship's wizard skips the bashrc hook
    when writing elsewhere.
    """
    theme_path = cfg.target or found.theme_path
    theme_path.parent.mkdir(parents=True, exist_ok=True)
    saved_backup = backup(theme_path) if theme_path.exists() and not _looks_generated(theme_path) else None
    theme_path.write_text(text, encoding="utf-8")

    if cfg.target is not None:
        return theme_path, saved_backup

    user_path = found.user_config_path
    user_path.parent.mkdir(parents=True, exist_ok=True)
    block = render.source_block(theme_path)
    new_user_text = render.splice_source(found.user_config_text, block)
    user_path.write_text(new_user_text, encoding="utf-8")
    return theme_path, saved_backup


# ---------------------------------------------------------------------------
# The flow
# ---------------------------------------------------------------------------

_MENU = {
    "save": "Save this configuration",
    "look": "Change the palette or colours",
    "qol": "Change quality-of-life settings",
    "check": "Check this against tmux",
    "text": "Show the generated theme file",
    "cancel": "Cancel without saving",
}


def run(*, target: Path | None = None) -> TmuxConfig | None:
    """Walk the wizard. Returns the config, or None if the user cancelled.

    `target` overrides where the theme file is written (`--output`); in that mode
    the user's own config is left untouched (mirrors starship's `--output`), and
    the wizard prints a `tmux -f` command to try the theme instead.
    """
    found = detect.inspect()
    cfg = detect.suggest(found)
    if target is not None:
        cfg.target = target

    ui.section("Configure tmux")
    ui.dim("Pick a palette, toggle the quality-of-life settings, and watch the swatches.")
    ui.dim("Nothing is written until you save. Ctrl-C to bail out.")
    ui.console.print()
    _report(found)

    ui.console.print()
    _ask_look(cfg)
    _ask_qol(cfg)

    while True:
        _show_preview(cfg, found)
        action = _select(
            "Looks good?",
            [questionary.Choice(title=label, value=key) for key, label in _MENU.items()],
            "save",
        )
        if action == "save":
            break
        if action == "cancel":
            ui.dim("Cancelled — nothing was written.")
            return None
        if action == "text":
            ui.code_block(render.to_text(cfg), language="sh")
            continue
        if action == "check":
            _run_check(cfg, render.to_text(cfg))
            continue
        if action == "look":
            _ask_look(cfg)
        elif action == "qol":
            _ask_qol(cfg)

    text = render.to_text(cfg)

    if not _run_check(cfg, text, quiet_when_ok=True) and not ui.confirm(
        "Some checks failed. Save anyway?", default=False
    ):
        ui.dim("Nothing was written.")
        return None

    path = cfg.target or found.theme_path
    if path.exists() and not _looks_generated(path) and target is None:
        ui.console.print()
        ui.warn(f"{path} was not written by this wizard — it will be replaced.")
        lines = render.diff(found.theme_text, text)
        if lines:
            ui.code_block("\n".join(lines), language="diff")
        ui.dim("  A timestamped backup is kept.")
        if not ui.confirm("Overwrite it?", default=False):
            ui.dim("Cancelled — nothing was written.")
            return None

    written, saved_backup = save(cfg, found, text)
    ui.console.print()
    ui.success(f"Saved {written}")
    if saved_backup:
        ui.dim(f"  Previous version backed up to {saved_backup.name}")

    if cfg.target is not None:
        ui.console.print()
        ui.dim("Your own config was left alone (--output). Try the theme with:")
        ui.code_block(f"tmux -f {written} new-session", language="sh")
    else:
        ui.dim(f"Source block: {found.user_config_path}")
        if found.installed:
            ui.console.print()
            ui.dim("Apply now, without restarting tmux:")
            ui.code_block(f"tmux source-file {written}", language="sh")
        else:
            ui.console.print()
            ui.dim("Install tmux (devstuff install tmux) and the theme applies on first start.")
    ui.dim(f"Re-run any time:  devstuff configure tmux   ·   edit: {written}")
    ui.console.print()
    return cfg


__all__ = ["backup", "config_path", "run", "save"]
