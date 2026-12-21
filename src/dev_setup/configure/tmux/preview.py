"""Terminal-rendered swatches for the wizard's preview.

tmux has no headless "render my status bar" mode, and driving a real session
just to show colours would be heavy; the agreed preview (Sawyer, 2026-12-10) is
terminal-rendered swatches instead: a mock status bar, window list, pane borders
and message line drawn with Rich, coloured with the *same* tmux colour strings
the config will contain. Rich parses every tmux colour we can emit except the
unhyphenated brights and ``colourN`` — :func:`to_rich` bridges exactly those.

The mock is deliberately literal: it shows the colours and structure, not tmux's
exact layout glyphs. What it cannot show (fonts, bold rendering quirks) is what
:mod:`validate` checks against the real binary instead.
"""

from __future__ import annotations

import re

from rich.style import Style
from rich.text import Text

from dev_setup.configure.tmux.model import TmuxConfig

_BRIGHT_RE = re.compile(r"^bright(black|red|green|yellow|blue|magenta|cyan|white)$")
_COLOUR_N_RE = re.compile(r"^colour(\d{1,3})$")

# tmux named colours Rich does not know, mapped to their Rich equivalent.
_RICH_ALIASES = {"grey": "gray", "gray": "gray"}


def to_rich(colour: str) -> str:
    """Translate a tmux colour to something :class:`rich.style.Style` parses.

    ``#rrggbb`` and ``default`` pass through unchanged; ``brightblack`` becomes
    Rich's ``bright_black``; ``colour196`` becomes ``color(196)``; anything else
    is handed to Rich as-is (the named colours Rich and tmux share).
    """
    text = colour.strip()
    bright = _BRIGHT_RE.match(text)
    if bright:
        return f"bright_{bright.group(1)}"
    indexed = _COLOUR_N_RE.match(text)
    if indexed:
        return f"color({indexed.group(1)})"
    return _RICH_ALIASES.get(text, text)


def _fg_bg(fg: str, bg: str, *, bold: bool = False) -> Style:
    # Rich 15 parses `"fg on bg"` — the old `"fg=X bg=Y"` prefix syntax is gone
    # (measured: StyleSyntaxError). "default" passes through as both accept it.
    parts = [to_rich(fg), "on", to_rich(bg)]
    if bold:
        parts.append("bold")
    return Style.parse(" ".join(parts))


def render(cfg: TmuxConfig, width: int = 72) -> list[Text]:
    """The mock tmux screen for `cfg`, as Rich text lines.

    Structure: a status bar (session + window list left, clock right), two pane
    borders (one active), and a message line. Colours come from the resolved
    palette, so overrides show up here too.
    """
    bar_bg = cfg.color("bar_bg")
    bar_fg = cfg.color("bar_fg")
    accent = cfg.color("accent")
    muted = cfg.color("muted")
    warn = cfg.color("warn")

    lines: list[Text] = []

    # -- status bar ------------------------------------------------------------
    bar = Text()
    left = Text(" devstuff ", style=_fg_bg(bar_fg, bar_bg, bold=True))
    bar.append_text(left)
    for name, current in (("1:shell", False), ("2:build", True), ("3:notes", False)):
        style = _fg_bg(accent, bar_bg, bold=True) if current else _fg_bg(muted, bar_bg)
        bar.append_text(Text(f" {name} ", style=style))
    pad = max(1, width - _visible_len(bar))
    bar.append_text(Text(" " * pad))
    # The big-clock colour option styles the clock overlay; on the bar itself the
    # right segment simply uses the accent, matching what the mock shows below.
    bar.append_text(Text(" 21:04 ", style=_fg_bg(accent, bar_bg)))
    lines.append(bar)

    # -- pane borders ------------------------------------------------------------
    active_style = _fg_bg(accent, "default")
    idle_style = _fg_bg(muted, "default")
    inner = max(4, width - 4)
    lines.append(Text("┌" + "─" * (width - 2) + "┐", style=active_style))
    lines.append(Text("│", style=active_style) + Text(" " * (width - 2)) + Text("│", style=active_style))
    body = Text()
    body.append(Text("│", style=active_style))
    body.append(Text(f" active pane {inner - 4} cols ", style=_fg_bg(bar_fg, "default")))
    body.append(Text(" " * max(0, inner - len(f" active pane {inner - 4} cols "))))
    body.append(Text("│", style=active_style))
    lines.append(body)
    lines.append(Text("└" + "═" * (width - 2) + "┘", style=idle_style))

    # -- message line -------------------------------------------------------------
    msg = Text()
    msg_style = _fg_bg(warn, bar_bg)
    msg.append_text(Text(" [new-window] ", style=msg_style))
    msg.append_text(Text(" command: ", style=_fg_bg(bar_fg, "default")))
    lines.append(msg)

    return lines


def _visible_len(text: Text) -> int:
    """Approximate printed width of `text` (tabs and control chars excluded)."""
    return len(text.plain)


def swatch_rows(cfg: TmuxConfig) -> list[tuple[str, str]]:
    """(label, colour) for every palette role — the colour-table preview."""
    from dev_setup.configure.tmux.model import COLOR_ROLES, ROLE_LABELS

    return [(ROLE_LABELS[role], cfg.color(role)) for role in COLOR_ROLES]


__all__ = ["render", "swatch_rows", "to_rich"]
