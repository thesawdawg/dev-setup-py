import click

from dev_setup import __version__, features, verbose


def _disabled_callback(key: str) -> click.Command:
    """The callback of a disabled add-on's stub: name the command that enables it."""

    def callback(**_: object) -> None:
        raise click.ClickException(
            f"The '{key}' add-on is off. Enable it with: devstuff features {key} on"
        )

    return callback


class FeatureGroup(click.Group):
    """A Click group that gates add-on commands on their feature flag.

    Gating happens at lookup time, not registration time, so toggling a feature
    takes effect on the next lookup in the same process (and in tests reusing
    the imported group). A disabled add-on is hidden from --help but stays
    resolvable, failing with an error that names the enable command
    (docs/specs/addons/, FR-2/FR-3, D-3).
    """

    # add-on key -> the command names (aliases included) it owns.
    addon_names: dict[str, tuple[str, ...]] = {}

    def _disabled_addon(self, name: str) -> str | None:
        for key, names in self.addon_names.items():
            if name in names and not features.enabled(key):
                return key
        return None

    def list_commands(self, ctx: click.Context) -> list[str]:
        return [
            name for name in super().list_commands(ctx)
            if self._disabled_addon(name) is None
        ]

    def get_command(self, ctx: click.Context, name: str) -> click.Command | None:
        key = self._disabled_addon(name)
        if key is None:
            return super().get_command(ctx, name)
        return click.Command(
            name,
            hidden=True,
            short_help=f"add-on (off) — enable with: devstuff features {key} on",
            callback=_disabled_callback(key),
        )


@click.group(
    cls=FeatureGroup,
    invoke_without_command=True,
    context_settings={"help_option_names": ["-h", "--help"]},
)
@verbose.option
@click.pass_context
def cli(ctx: click.Context) -> None:
    if ctx.invoked_subcommand is None:
        from dev_setup.commands.help_cmd import print_help
        print_help()


@cli.command("version")
def version_cmd() -> None:
    """Print version and exit."""
    click.echo(f"devstuff {__version__}")


def _register_commands() -> None:
    from dev_setup.commands.add_cmd import add_cmd
    from dev_setup.commands.agent_cmd import agent_cmd
    from dev_setup.commands.catalog_cmd import catalog_cmd
    from dev_setup.commands.configure_cmd import configure_cmd
    from dev_setup.commands.delete_cmd import delete_cmd
    from dev_setup.commands.docs_cmd import docs_cmd
    from dev_setup.commands.doctor_cmd import doctor_cmd
    from dev_setup.commands.features_cmd import features_cmd
    from dev_setup.commands.functions_cmd import functions_cmd
    from dev_setup.commands.install_cmd import install_cmd
    from dev_setup.commands.links_cmd import links_cmd
    from dev_setup.commands.list_cmd import list_cmd
    from dev_setup.commands.mcp_cmd import mcp_cmd
    from dev_setup.commands.outdated_cmd import outdated_cmd
    from dev_setup.commands.profile_cmd import profile_cmd
    from dev_setup.commands.remove_cmd import remove_cmd
    from dev_setup.commands.run_cmd import run_cmd
    from dev_setup.commands.skills_cmd import skills_cmd
    from dev_setup.commands.tui_cmd import tui_cmd
    from dev_setup.commands.update_cmd import update_cmd

    cli.add_command(list_cmd, "list")
    cli.add_command(install_cmd, "install")
    cli.add_command(remove_cmd, "remove")
    cli.add_command(remove_cmd, "uninstall")
    cli.add_command(doctor_cmd, "doctor")
    cli.add_command(update_cmd, "update")
    cli.add_command(outdated_cmd, "outdated")
    cli.add_command(profile_cmd, "profile")
    cli.add_command(configure_cmd, "configure")
    cli.add_command(configure_cmd, "config")
    cli.add_command(add_cmd, "add")
    cli.add_command(delete_cmd, "delete")
    cli.add_command(delete_cmd, "rm")
    cli.add_command(docs_cmd, "docs")
    cli.add_command(catalog_cmd, "catalog")
    cli.add_command(run_cmd, "run")
    cli.add_command(functions_cmd, "functions")
    cli.add_command(links_cmd, "links")
    cli.add_command(links_cmd, "link")
    cli.add_command(skills_cmd, "skills")
    cli.add_command(agent_cmd, "agent")
    cli.add_command(mcp_cmd, "mcp")
    cli.add_command(tui_cmd, "tui")
    cli.add_command(features_cmd, "features")

    # Which registered names each add-on owns, aliases included; FeatureGroup
    # gates these at lookup time on the saved feature flags.
    cli.addon_names = {
        "agent": ("agent",),
        "mcp": ("mcp",),
        "tui": ("tui",),
        "skills": ("skills",),
        "links": ("links", "link"),
    }

    _add_verbose_option(cli)


def _add_verbose_option(group: click.Group) -> None:
    """Give every command and subcommand `-v`/`-vv`, recursively.

    Done centrally rather than by decorating each command so that the flag is accepted
    everywhere it could plausibly be typed — `devstuff -v install x`, `devstuff install
    -v x`, `devstuff functions -v enable k` all work, and no command can be forgotten.
    Aliases (`remove`/`uninstall`) share one Command object, hence the seen-set.
    """
    seen: set[int] = set()

    def walk(cmd: click.Command) -> None:
        if id(cmd) in seen:
            return
        seen.add(id(cmd))
        if not any("--verbose" in p.opts for p in cmd.params):
            verbose.option(cmd)
        if isinstance(cmd, click.Group):
            for sub in cmd.commands.values():
                walk(sub)

    for command in group.commands.values():
        walk(command)


_register_commands()
