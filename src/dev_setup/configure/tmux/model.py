"""The complete state of a tmux look-and-feel the wizard can build.

Everything the renderer, the swatch preview and the round-trip parser need lives
in these tables, so adding a palette or a style role is a data change.

Colour values are **tmux** colours, measured against tmux 3.6 (not starship's):
`#rrggbb`, `colourN`, `default`, or one of the named colours — and the bright
names are unhyphenated (`brightblack`, not `bright-black`, which tmux rejects).
The hex families are borrowed from the starship configurator's palettes so the
prompt and the multiplexer can match; `bar_fg` values are each theme's canonical
text colour, which starship's tables do not carry.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------------------
# Palettes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Palette:
    key: str
    label: str
    description: str
    # role -> tmux colour. Roles: bar_bg, bar_fg, accent, muted, warn.
    colors: dict[str, str]


PALETTES: dict[str, Palette] = {
    "terminal": Palette(
        key="terminal",
        label="Terminal colours",
        description="ANSI names and `default` — the bar follows your terminal's own colours.",
        colors={
            "bar_bg": "default",
            "bar_fg": "default",
            "accent": "cyan",
            "muted": "brightblack",
            "warn": "yellow",
        },
    ),
    "catppuccin_mocha": Palette(
        key="catppuccin_mocha",
        label="Catppuccin Mocha",
        description="Soft pastels on a dark background.",
        colors={
            "bar_bg": "#1e1e2e",
            "bar_fg": "#cdd6f4",
            "accent": "#89b4fa",
            "muted": "#6c7086",
            "warn": "#f9e2af",
        },
    ),
    "nord": Palette(
        key="nord",
        label="Nord",
        description="Cool, low-contrast arctic blues.",
        colors={
            "bar_bg": "#2e3440",
            "bar_fg": "#d8dee9",
            "accent": "#81a1c1",
            "muted": "#4c566a",
            "warn": "#ebcb8b",
        },
    ),
    "gruvbox_dark": Palette(
        key="gruvbox_dark",
        label="Gruvbox Dark",
        description="Warm retro earth tones.",
        colors={
            "bar_bg": "#282828",
            "bar_fg": "#ebdbb2",
            "accent": "#83a598",
            "muted": "#665c54",
            "warn": "#fabd2f",
        },
    ),
    "tokyo_night": Palette(
        key="tokyo_night",
        label="Tokyo Night",
        description="Saturated neon on near-black.",
        colors={
            "bar_bg": "#1a1b26",
            "bar_fg": "#c0caf5",
            "accent": "#7aa2f7",
            "muted": "#565f89",
            "warn": "#e0af68",
        },
    ),
    "dracula": Palette(
        key="dracula",
        label="Dracula",
        description="High-contrast pinks and cyans on near-black.",
        colors={
            "bar_bg": "#282a36",
            "bar_fg": "#f8f8f2",
            "accent": "#8be9fd",
            "muted": "#6272a4",
            "warn": "#f1fa8c",
        },
    ),
    "rose_pine": Palette(
        key="rose_pine",
        label="Rosé Pine",
        description="Muted rose and pine on a deep plum background.",
        colors={
            "bar_bg": "#191724",
            "bar_fg": "#e0def4",
            "accent": "#9ccfd8",
            "muted": "#6e6a86",
            "warn": "#f6c177",
        },
    ),
    "catppuccin_latte": Palette(
        key="catppuccin_latte",
        label="Catppuccin Latte (light)",
        description="The one for light terminals — ink on a pale background.",
        colors={
            "bar_bg": "#eff1f5",
            "bar_fg": "#4c4f69",
            "accent": "#1e66f5",
            "muted": "#8c8fa1",
            "warn": "#df8e1d",
        },
    ),
}

DEFAULT_PALETTE = "catppuccin_mocha"  # the same default starship's wizard uses

# The palette roles a colour override can replace.
COLOR_ROLES: tuple[str, ...] = ("bar_bg", "bar_fg", "accent", "muted", "warn")

ROLE_LABELS: dict[str, str] = {
    "bar_bg": "Status-bar background",
    "bar_fg": "Status-bar text",
    "accent": "Accent (current window, active border, clock)",
    "muted": "Muted (inactive windows, idle borders)",
    "warn": "Warning (message and mode lines)",
}


# ---------------------------------------------------------------------------
# Style roles — which tmux option each piece of the look writes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StyleRole:
    """One tmux option the wizard styles, and the template that fills it.

    `template` is formatted with the resolved palette colours; `kind` is
    ``"style"`` for style options (`fg=`/`bg=`/attribute strings) and
    ``"colour"`` for the bare-colour options (`clock-mode-colour` & co), which
    take a single colour and nothing else.
    """

    key: str
    label: str
    option: str
    kind: str
    template: str


# Order matters only for reading: the renderer emits them in this order and the
# offline validator walks the same list.
STYLE_ROLES: dict[str, StyleRole] = {
    role.key: role
    for role in (
        StyleRole("status", "Status bar", "status-style", "style", "bg={bar_bg},fg={bar_fg}"),
        StyleRole(
            "window", "Window list", "window-status-style", "style", "fg={muted}"
        ),
        StyleRole(
            "window_current",
            "Current window",
            "window-status-current-style",
            "style",
            "fg={accent},bold",
        ),
        StyleRole(
            "pane_active",
            "Active pane border",
            "pane-active-border-style",
            "style",
            "fg={accent}",
        ),
        StyleRole(
            "pane", "Idle pane border", "pane-border-style", "style", "fg={muted}"
        ),
        StyleRole("message", "Message line", "message-style", "style", "bg={warn},fg={bar_bg}"),
        StyleRole("mode", "Mode indicator", "mode-style", "style", "bg={warn},fg={bar_bg}"),
        StyleRole("clock", "Big clock", "clock-mode-colour", "colour", "{accent}"),
        StyleRole(
            "panes_active",
            "Pane numbers (active)",
            "display-panes-active-colour",
            "colour",
            "{accent}",
        ),
        StyleRole(
            "panes", "Pane numbers", "display-panes-colour", "colour", "{muted}"
        ),
    )
}


# ---------------------------------------------------------------------------
# Quality-of-life settings
# ---------------------------------------------------------------------------

# Each entry: (config field, human label, the `set` lines it turns on, the
# value that means "off" when parsing an existing file back). None means the
# setting is a choice rather than a toggle (history-limit).
HISTORY_CHOICES: tuple[tuple[int | None, str], ...] = (
    (None, "Keep tmux's default (2000 lines)"),
    (10_000, "10,000 lines"),
    (50_000, "50,000 lines"),
    (100_000, "100,000 lines"),
)

ESCAPE_TIME = 10  # ms — the same value oh-my-tmux uses; tmux's default is 500


@dataclass
class TmuxConfig:
    """What the wizard writes. Mirrors the generated file one-for-one so a
    re-run of the wizard can read its own output back (see detect.suggest)."""

    palette: str = DEFAULT_PALETTE
    # Palette role -> literal tmux colour, replacing the palette's value for
    # that role everywhere it is used. Empty is the common path.
    color_overrides: dict[str, str] = field(default_factory=dict)

    mouse: bool = True
    history_limit: int | None = None  # None = leave tmux's default alone
    base_index: bool = False  # windows and panes start at 1
    renumber_windows: bool = False
    set_titles: bool = False
    focus_events: bool = False
    fast_escape: bool = False

    # `--output` target, when the command was given one (mirrors BatConfig).
    target: Path | None = None

    # -- resolved views the renderer and previews share ----------------------

    @property
    def palette_spec(self) -> Palette:
        return PALETTES[self.palette]

    def color(self, role: str) -> str:
        """The colour a palette role resolves to, override first."""
        if role in self.color_overrides:
            return self.color_overrides[role]
        return self.palette_spec.colors[role]

    def style(self, role_key: str) -> str:
        """The rendered value for one style role (style string or bare colour)."""
        role = STYLE_ROLES[role_key]
        return role.template.format(**{r: self.color(r) for r in COLOR_ROLES})

    def warnings(self) -> list[str]:
        """Advisory notes the wizard shows before saving."""
        out: list[str] = []
        if self.base_index and not self.renumber_windows:
            out.append(
                "Windows will start at 1 but keep their number when one closes — "
                "consider also enabling renumbering."
            )
        return out
