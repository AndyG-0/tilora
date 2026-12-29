from __future__ import annotations

import click

from tilora_cli.commands.config import config
from tilora_cli.commands.doctor import doctor
from tilora_cli.commands.kiosk import kiosk
from tilora_cli.commands.lifecycle import restart, start, status, stop
from tilora_cli.commands.logs import logs
from tilora_cli.commands.update import update
from tilora_cli.paths import InstallDirNotFoundError, resolve_install_paths


def _print_version(ctx: click.Context, _param: click.Parameter, value: bool) -> None:
    """The install's release from its git tags, not the package metadata.

    Releases are git tags (scripts/release.sh), so cli/pyproject.toml's
    version is never bumped. `--install-dir` is eager too, so when it comes
    first on the command line it is already in ctx.params; otherwise this
    falls back to $TILORA_INSTALL_DIR or ~/tilora.
    """
    if not value or ctx.resilient_parsing:
        return
    try:
        version = resolve_install_paths(ctx.params.get("install_dir")).version
    except InstallDirNotFoundError:
        version = "unknown (no install found)"
    click.echo(f"tilora {version}")
    ctx.exit()


@click.group()
@click.option(
    "--install-dir",
    envvar="TILORA_INSTALL_DIR",
    default=None,
    is_eager=True,  # read by --version's callback
    help="Path to the Tilora install directory (default: ~/tilora, or $TILORA_INSTALL_DIR).",
)
@click.option(
    "--version",
    is_flag=True,
    expose_value=False,
    is_eager=True,
    callback=_print_version,
    help="Show the installed Tilora release and exit.",
)
@click.pass_context
def cli(ctx: click.Context, install_dir: str | None) -> None:
    """Manage a native (systemd) Tilora installation."""
    ctx.obj = install_dir


cli.add_command(status)
cli.add_command(start)
cli.add_command(stop)
cli.add_command(restart)
cli.add_command(update)
cli.add_command(logs)
cli.add_command(config)
cli.add_command(doctor)
cli.add_command(kiosk)


if __name__ == "__main__":
    cli()
