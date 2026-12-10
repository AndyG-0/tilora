"""Checks GitHub releases for newer versions of the project.

Surfaces a simple "an update is available" signal to the UI
(`app.api.version`) — no auto-update, just notification. See `VERSION` at
the repo root for the current version and the project README for the
release-tagging convention (`vX.Y.Z`).

For native (systemd) installs the backend can also perform an in-place
update via `run_update()`, triggered through `app.api.system`.  It moves
the checkout to the latest code on the install's release channel, rebuilds
both services, and then execs a sudoers-granted restart wrapper that brings
everything back up.

Release channels (`TILORA_CHANNEL`): "stable" (default) follows the newest
`vX.Y.Z` tag; "edge" follows `main`.  Docker images bake the channel and
commit in at build time (see backend/Dockerfile); native installs get the
channel from backend/.env, written by deploy/install.sh.  The same checkout
logic lives in deploy/install.sh and deploy/update.sh — keep them in step.
"""

from __future__ import annotations

import asyncio
import functools
import logging
import os
import subprocess
from typing import Any

import httpx

from app.config import BACKEND_ROOT, settings

logger = logging.getLogger(__name__)

VERSION_PATH = BACKEND_ROOT.parent / "VERSION"

CURRENT_VERSION = VERSION_PATH.read_text().strip()

# subprocess.run's own timeout= actually terminates the child process and
# raises TimeoutExpired, unlike asyncio.wait_for around an already-blocking
# call — that's what makes these real bounds rather than just giving up on
# an already-permanently-stuck asyncio.to_thread worker (same shared pool as
# every other to_thread call in the app; see icloud_photos.py for the fuller
# writeup of that risk).
_GIT_TIMEOUT_SECONDS = 60
_GIT_MERGE_TIMEOUT_SECONDS = 30
_BUILD_STEP_TIMEOUT_SECONDS = 300
_RESTART_TIMEOUT_SECONDS = 30

# Set to "native" by deploy/install.sh in backend/.env; absent (empty) on
# Docker and manual setups.  Determines whether the "Update now" UI button
# and /api/system/update endpoint are available.
INSTALL_METHOD = os.environ.get("TILORA_INSTALL_METHOD", "")

# "stable" or "edge" — see the module docstring.
CHANNEL = os.environ.get("TILORA_CHANNEL", "").strip().lower() or "stable"

# Repo root — one level above BACKEND_ROOT (which is backend/).  Used by
# run_update() to locate the git checkout and frontend directory.
INSTALL_DIR = BACKEND_ROOT.parent

# Populated by `check_for_update`; kept as the last-known-good result if a
# check fails, rather than resetting to "no update" on a transient error.
_latest: dict[str, Any] = {"latest_version": None, "release_url": None}

# Tracks the state of an in-progress in-place update (native installs only).
# `running` is True from the moment run_update() starts until it finishes
# (either by completing the restart or by erroring out).  `error` holds the
# last failure message so the UI can surface it.
_update_state: dict[str, Any] = {"running": False, "error": None}


def _version_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _is_newer(latest: str | None, current: str) -> bool:
    if latest is None:
        return False
    return _version_tuple(latest) > _version_tuple(current)


async def check_for_update() -> None:
    url = f"https://api.github.com/repos/{settings.github_repo}/releases/latest"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(url, headers={"Accept": "application/vnd.github+json"})
            response.raise_for_status()
            data = response.json()
        _latest["latest_version"] = data["tag_name"].lstrip("v")
        _latest["release_url"] = data["html_url"]
    except Exception:
        # Leave the previous result in place — a network blip or GitHub
        # rate limit shouldn't flip the UI back to "no update available".
        logger.exception("Failed to check for updates")


@functools.cache
def _current_commit() -> str:
    """Short commit SHA of the running code, or "" if unknown.

    Docker images get it as TILORA_COMMIT at build time (there's no .git in
    the image); native installs are a git checkout, so ask git once.
    """
    commit = os.environ.get("TILORA_COMMIT", "").strip()
    if commit or INSTALL_METHOD != "native":
        return commit[:7]
    try:
        result = subprocess.run(
            ["git", "-C", str(INSTALL_DIR), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def get_update_status() -> dict[str, Any]:
    latest_version = _latest["latest_version"]
    return {
        "current_version": CURRENT_VERSION,
        "channel": CHANNEL,
        "commit": _current_commit(),
        "latest_version": latest_version,
        "update_available": _is_newer(latest_version, CURRENT_VERSION),
        "release_url": _latest["release_url"],
        "install_method": INSTALL_METHOD,
        "update_running": _update_state["running"],
    }


def _git(*args: str, timeout: int = _GIT_TIMEOUT_SECONDS, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(INSTALL_DIR), *args],
        check=check,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _sync_checkout() -> None:
    """Move the native checkout to the newest code on this install's channel.

    edge (or an explicit TILORA_REPOSITORY_REF branch): fast-forward the
    branch.  stable: detach at the newest vX.Y.Z tag, unless HEAD isn't an
    ancestor of it — an install that was following main is already ahead of
    the last release, and moving back would run older code against a DB
    that newer migrations have touched.  It stays put until the next release
    catches up.  Mirrors sync_repository in deploy/install.sh/update.sh.
    """
    branch = os.environ.get("TILORA_REPOSITORY_REF", "").strip()
    if branch or CHANNEL == "edge":
        branch = branch or "main"
        _git("fetch", "--quiet", "origin", branch)
        _git("checkout", "--quiet", branch, timeout=_GIT_MERGE_TIMEOUT_SECONDS)
        _git("merge", "--ff-only", f"origin/{branch}", timeout=_GIT_MERGE_TIMEOUT_SECONDS)
        return

    _git("fetch", "--quiet", "--tags", "--force", "origin")
    tags = _git("tag", "--list", "v*.*.*", "--sort=-v:refname", timeout=_GIT_MERGE_TIMEOUT_SECONDS).stdout.split()
    if not tags:
        raise RuntimeError("No vX.Y.Z release tags found in origin")
    tag = tags[0]
    ancestor = _git("merge-base", "--is-ancestor", "HEAD", tag, timeout=_GIT_MERGE_TIMEOUT_SECONDS, check=False)
    if ancestor.returncode == 1:
        logger.warning("Checkout is ahead of %s — staying on the current commit until the next stable release", tag)
        return
    if ancestor.returncode != 0:
        raise RuntimeError(f"git merge-base failed: {ancestor.stderr.strip()}")
    _git("checkout", "--quiet", "--detach", tag, timeout=_GIT_MERGE_TIMEOUT_SECONDS)


async def run_update() -> None:
    """Sync to the channel's latest code, rebuild both services, and restart via sudoers wrapper.

    Runs as a FastAPI background task (see app.api.system).  The final step
    — `sudo deploy/restart.sh` — kills this process; systemd restarts the
    backend automatically, so the frontend's health-check poll eventually
    succeeds and the UI knows the update is done.

    Any subprocess failure sets _update_state["error"] and leaves the
    services running with whatever code they had before.
    """
    _update_state["running"] = True
    _update_state["error"] = None
    restart_script = str(INSTALL_DIR / "deploy" / "restart.sh")
    try:
        logger.info("Starting in-place update (channel=%s)", CHANNEL)

        await asyncio.to_thread(_sync_checkout)

        uv_bin = os.path.expanduser("~/.local/bin/uv")
        env = {**os.environ, "PATH": f"{os.path.dirname(uv_bin)}:{os.environ.get('PATH', '')}"}
        await asyncio.to_thread(
            subprocess.run,
            [uv_bin, "sync"],
            cwd=str(INSTALL_DIR / "backend"),
            check=True,
            capture_output=True,
            env=env,
            timeout=_BUILD_STEP_TIMEOUT_SECONDS,
        )

        await asyncio.to_thread(
            subprocess.run,
            ["npm", "ci"],
            cwd=str(INSTALL_DIR / "frontend"),
            check=True,
            capture_output=True,
            timeout=_BUILD_STEP_TIMEOUT_SECONDS,
        )
        await asyncio.to_thread(
            subprocess.run,
            ["npm", "run", "build"],
            cwd=str(INSTALL_DIR / "frontend"),
            check=True,
            capture_output=True,
            timeout=_BUILD_STEP_TIMEOUT_SECONDS,
        )

        logger.info("Build complete — restarting services via %s", restart_script)
        # This kills the process on success, so this await normally never
        # returns; the timeout only guards against restart.sh itself hanging
        # (e.g. a sudoers misconfiguration) instead of blocking a shared
        # thread-pool worker forever.
        await asyncio.to_thread(
            subprocess.run,
            ["sudo", restart_script],
            check=True,
            timeout=_RESTART_TIMEOUT_SECONDS,
        )
    except Exception:
        logger.exception("In-place update failed")
        _update_state["error"] = "Update failed — check the service logs for details."
    finally:
        # Only reached if the restart itself failed (successful restart kills us).
        _update_state["running"] = False


def schedule_update_check(scheduler: Any) -> None:
    from apscheduler.triggers.cron import CronTrigger

    scheduler.add_job(
        check_for_update,
        trigger=CronTrigger.from_crontab("0 6 * * *"),
        id="update-check",
        replace_existing=True,
    )
