"""`tilora update` — native-install update on the configured release channel.

Ports the exact sequence deploy/update.sh and
backend/app/update_check.py::run_update() already perform: move the
checkout to the channel's newest code (stable: newest vX.Y.Z tag; edge:
fast-forward main), `uv sync` the backend, rebuild the frontend, restart
via systemctl, then wait for the health check. Kept as a standalone,
synchronous command (rather than calling into the backend) since it needs
to work even when the backend is down or mid-upgrade.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import click

from tilora_cli.constants import SERVICE_UNITS
from tilora_cli.env_file import get_env_value, set_env_value
from tilora_cli.health import wait_for_health
from tilora_cli.paths import InstallPaths, get_paths
from tilora_cli.releases import TAG_LIST_ARGS, newest_release_tag
from tilora_cli.subprocess_utils import run, run_streaming


def _resolve_uv_binary() -> str:
    found = shutil.which("uv")
    if found:
        return found
    local_uv = Path.home() / ".local" / "bin" / "uv"
    if local_uv.is_file():
        return str(local_uv)
    raise click.ClickException("`uv` not found on PATH or in ~/.local/bin. Install it first: https://astral.sh/uv")


CHANNELS = ("stable", "edge")


def _follow_branch(paths: InstallPaths, branch: str) -> None:
    click.echo(f"Fetching {branch}...")
    run(["git", "fetch", "--quiet", "origin", branch], cwd=paths.install_dir)
    run(["git", "checkout", "--quiet", branch], cwd=paths.install_dir)
    run(["git", "merge", "--ff-only", f"origin/{branch}"], cwd=paths.install_dir)


def _follow_latest_release(paths: InstallPaths) -> None:
    """Detach at the newest vX.Y.Z tag (never an -rc), unless HEAD is already ahead of it.

    An install that was following main can be ahead of the last release;
    moving back would run older code against a database that newer
    migrations have touched, so it stays put until a release catches up.
    Same logic as deploy/update.sh and backend/app/update_check.py.
    """
    click.echo("Fetching release tags...")
    run(["git", "fetch", "--quiet", "--tags", "--force", "origin"], cwd=paths.install_dir)
    tag = newest_release_tag(run(TAG_LIST_ARGS, cwd=paths.install_dir).stdout)
    if tag is None:
        raise click.ClickException("No vX.Y.Z release tags found. Use `--channel edge` to follow main.")
    ancestor = run(["git", "merge-base", "--is-ancestor", "HEAD", tag], cwd=paths.install_dir, check=False)
    if ancestor.returncode == 1:
        click.echo(f"Current checkout is newer than {tag}; staying on it until the next stable release.")
        return
    if ancestor.returncode != 0:
        raise click.ClickException(f"`git merge-base` failed:\n{ancestor.stderr.strip()}")
    click.echo(f"Using stable release {tag}...")
    run(["git", "checkout", "--quiet", "--detach", tag], cwd=paths.install_dir)


@click.command()
@click.option(
    "--channel",
    type=click.Choice(CHANNELS),
    default=None,
    help="Release channel: stable (newest release tag) or edge (main). Saved to backend/.env. "
    "Defaults to the saved channel, else stable.",
)
@click.option(
    "--ref",
    "repository_ref",
    envvar="TILORA_REPOSITORY_REF",
    default=None,
    help="Fast-forward this branch instead of following the channel (for testing).",
)
@click.pass_context
def update(ctx: click.Context, channel: str | None, repository_ref: str | None) -> None:
    """Update to the newest code on the release channel, rebuild, and restart."""
    if os.geteuid() == 0:
        raise click.ClickException("Run this as the non-root account that owns the Tilora installation.")

    paths = get_paths(ctx)
    uv_bin = _resolve_uv_binary()
    env_path = paths.backend_dir / ".env"

    if channel is not None:
        # The backend reads TILORA_CHANNEL from this file (systemd EnvironmentFile)
        # when the restart below brings it back up.
        set_env_value(env_path, "TILORA_CHANNEL", channel)
    else:
        channel = (get_env_value(env_path, "TILORA_CHANNEL") or "stable").strip().lower()
        if channel not in CHANNELS:
            raise click.ClickException(f"Invalid TILORA_CHANNEL '{channel}' in {env_path}. Use stable or edge.")

    if repository_ref:
        _follow_branch(paths, repository_ref)
    elif channel == "edge":
        _follow_branch(paths, "main")
    else:
        _follow_latest_release(paths)

    click.echo("Installing backend dependencies...")
    run([uv_bin, "sync"], cwd=paths.backend_dir)

    click.echo("Building frontend...")
    run(["npm", "ci"], cwd=paths.frontend_dir)
    run(["npm", "run", "build"], cwd=paths.frontend_dir)

    click.echo("Restarting services (sudo)...")
    if run_streaming(["sudo", "systemctl", "restart", *SERVICE_UNITS]) != 0:
        raise click.ClickException("Failed to restart services.")

    wait_for_health()

    new_paths = get_paths(ctx)
    click.secho(f"Updated to {new_paths.version} ({channel} channel).", fg="green")
