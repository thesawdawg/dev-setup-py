from rich.columns import Columns
from rich.text import Text

from dev_setup import features, ui
from dev_setup.catalog import USER_CATALOG_PATH

_CATEGORY_DESC = {
    "core": "Always-installed tools (Docker, NVM, uv)",
    "tools": "Optional utilities (lazygit, htop, bat)",
    "ai-tools": "AI coding agents and assistants",
    "customization": "Prompt and shell customization",
    "languages": "Programming language runtimes",
    "custom": "User-added packages",
}


# Core commands, always shown. Add-on rows come from the features registry
# below, so the help output and `devstuff features` can never disagree.
_CORE_ROWS = [
    ("list",    "[--installed] [--available] [category]", "List packages"),
    ("install", "[package ...]",                          "Install packages (interactive if no args)"),
    ("remove",  "<package ...>",                          "Uninstall installed packages"),
    ("update",  "[package ...] [--version]",              "Update packages (interactive if no args)"),
    ("outdated", "[package ...] [--json]",               "Show which installed packages have updates"),
    ("profile", "<snapshot|diff|apply> [...]",        "Save, compare or apply this machine's tools"),
    ("config", "terminal-input [on|off]", "Show or change installer terminal access"),
    ("configure", "[tool] [--list] [--path]",             "Set up a tool with a guided wizard"),
    ("add",     "",                                        "Add a custom package (guided wizard)"),
    ("delete",  "<key>",                                  "Remove a custom package from the registry"),
    ("doctor",  "[--fix] [--check-only]",                 "Diagnose and repair the installation"),
    ("catalog", "<path|export|import>",                   "Manage YAML tool catalogs"),
    ("docs",    "<package>",                              "Open documentation in browser"),
    ("run",     "<function> [args...]",                   "Run a function/script"),
    ("functions", "<list|enable|disable|path>",           "Manage functions/scripts"),
    ("features", "[<key> on|off]",                        "List add-ons, or enable/disable one"),
    ("version", "",                                        "Show version"),
]


def _addon_row(addon: features.Addon, on: bool) -> tuple[str, str, Text]:
    """One add-on row: live description when on, a dimmed hint when off."""
    if on:
        return (addon.key, "", addon.description)
    desc = Text.assemble(
        (addon.description, ""),
        (f"  (off — devstuff features {addon.key} on)", ui.GRAY),
    )
    return (addon.key, "", desc)


def print_help() -> None:
    ui.print_banner()
    ui.console.print("[bold]USAGE[/]")
    ui.console.print("  devstuff [bold cyan]<command>[/] [OPTIONS] [ARGS]\n")

    ui.console.print("[bold]COMMANDS[/]")
    rows = [
        *(_CORE_ROWS[:-1]),  # everything except the version row …
        *[_addon_row(addon, on) for addon, on in features.statuses()],
        _CORE_ROWS[-1],      # … then version, last as before.
    ]
    tbl = ui.table(bordered=False, show_header=False)
    tbl.add_column("cmd", style="bold cyan", no_wrap=True)
    tbl.add_column("args", style=ui.GRAY, no_wrap=True)
    tbl.add_column("desc", ratio=1)
    for cmd, args, desc in rows:
        # args goes in as Text: strings like "[category]" are valid Rich markup
        # tags and would be silently swallowed from a plain str cell.
        tbl.add_row(f"  {cmd}", Text(args), desc)
    ui.console.print(tbl)

    ui.console.print()
    ui.console.print("[bold]EXAMPLES[/]")
    examples = [
        "devstuff list",
        "devstuff list core",
        "devstuff list --installed",
        "devstuff install docker nvm",
        "devstuff install",
        "devstuff remove htop",
        "devstuff update nvm",
        "devstuff update pi --version 1.2.3",
        "devstuff update",
        "devstuff configure starship",
        "devstuff add",
        "devstuff delete my-tool",
        "devstuff doctor",
        "devstuff doctor --fix",
        "devstuff catalog export",
        "devstuff functions list",
        "devstuff functions enable ssh-agent-key",
        "devstuff links search docker",
        "devstuff links open uv-docs",
        "devstuff agent",
        "devstuff agent --setup",
        'devstuff agent --print "what node tools are available?"',
        "ssh-agent-key ~/.ssh/id_ed25519",
    ]
    # Examples naming a disabled add-on's command would be dead ends; drop them.
    addon_keys = set(features.addon_keys())
    examples = [
        ex for ex in examples
        if not (len(ex.split()) > 1 and ex.split()[1] in addon_keys
                and not features.enabled(ex.split()[1]))
    ]
    items = [
        Text.assemble(("  $ ", ui.GRAY), (ex, "green")) for ex in examples
    ]
    ui.console.print(Columns(items, column_first=True, padding=(0, 3)))

    from dev_setup import registry

    ui.console.print()
    ui.console.print("[bold]CATEGORIES[/]")
    _ORDER = {"core": 0, "tools": 1, "custom": 999}
    cats = sorted(
        {t.category for t in registry.all_tools()},
        key=lambda c: (_ORDER.get(c, 500), c),
    )
    for cat in cats:
        desc = _CATEGORY_DESC.get(cat, "")
        ui.console.print(f"  [cyan]{cat:<14}[/] [{ui.GRAY}]{desc}[/]")

    ui.console.print()
    ui.console.print("[bold]CONFIG[/]")
    ui.console.print(f"  User catalog: [{ui.GRAY}]{USER_CATALOG_PATH}[/]\n")
