"""`devstuff features` — list the add-ons and enable or disable them."""

from __future__ import annotations

import click
import yaml
from rich.text import Text

from dev_setup import features, settings, ui


def _print_list() -> None:
    ui.console.print("[bold]ADD-ONS[/]")
    ui.console.print("  Toggle: [cyan]devstuff features <key> on|off[/]\n")
    tbl = ui.table(bordered=False, show_header=False)
    tbl.add_column("key", style="bold cyan", no_wrap=True)
    tbl.add_column("state", no_wrap=True)
    tbl.add_column("desc", ratio=1)
    for addon, on in features.statuses():
        state = Text("on", style="green") if on else Text("off", style=ui.GRAY)
        tbl.add_row(f"  {addon.key}", state, addon.description)
    ui.console.print(tbl)


@click.command("features")
@click.argument("key", required=False)
@click.argument("value", required=False, type=click.Choice(["on", "off"]))
def features_cmd(key: str | None, value: str | None) -> None:
    """List add-ons, or enable/disable one: 'features <key> on|off'."""
    if key is None and value is None:
        _print_list()
        return
    if key is None or value is None:
        raise click.UsageError(
            "Use 'devstuff features' to list, or "
            "'devstuff features <key> on|off' to change one."
        )
    addon = features.get(key)
    if addon is None:
        known = ", ".join(features.addon_keys())
        raise click.UsageError(f"Unknown add-on '{key}'. Known add-ons: {known}.")
    try:
        features.set_enabled(key, value == "on")
    except (OSError, ValueError, yaml.YAMLError) as exc:
        # A corrupt settings file must fail with a path, not a traceback
        # (same contract as `config terminal-input on`).
        raise click.ClickException(f"{settings.SETTINGS_PATH}: {exc}") from exc
    ui.console.print(f"Add-on [bold]{addon.key}[/] is now [bold]{value}[/].")
    if value == "on":
        ui.dim(f"Try: devstuff {addon.key} --help")
