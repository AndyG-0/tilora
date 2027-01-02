"""Checks GitHub releases for newer versions of the project.

Surfaces a simple "an update is available" signal to the UI
(`app.api.version`) — no auto-update, just notification.

Versions are git tags: scripts/release.sh (the Promote workflow) promotes
a commit that already ran on edge to a `vX.Y.Z` GitHub release without
rebuilding anything, so neither the code nor the
Docker image knows its own version number.  What the running code does know
is its commit: Docker images get it as TILORA_COMMIT when the edge workflow
builds them, native installs ask git.  The update check compares that
commit with the latest release on GitHub (the compare API), and the version
shown is `git describe` on a native install, or derived from the same
comparison for Docker.

For native (systemd) installs the backend can also perform an in-place
update via `run_update()`, triggered through `app.api.system`.  It moves
the checkout to the latest code on the install's release channel, rebuilds
both services, and then execs a sudoers-granted restart wrapper that brings
everything back up.

Release channels (`TILORA_CHANNEL`): "stable" (default) follows the newest
`vX.Y.Z` tag; "edge" follows `main`.  It is read at run time, never baked
into an image: native installs get it from
backend/.env, written by deploy/install.sh; docker-compose.prod.yml passes
the image tag it pulls.  The same checkout logic lives in deploy/install.sh
and deploy/update.sh — keep them in step.
"""

from __future__ import annotations

import asyncio
import functools
import logging
import os
import re
import subprocess
from typing import Any

import httpx

from app.config import BACKEND_ROOT, settings

logger = logging.getLogger(__name__)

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

# A stable release tag.  The moving channel tags (`edge`, `stable`) and
# `vX.Y.Z-rc.N` release candidates (release.sh's optional test channel,
# unused here) never match.
_RELEASE_TAG = re.compile(r"v\d+\.\d+\.\d+")
_COMMIT_SHA = re.compile(r"[0-9a-f]{7,40}")

# Set to "native" by deploy/install.sh in backend/.env; absent (empty) on
# Docker and manual setups.  Determines whether the "Update now" UI button
# and /api/system/update endpoint are available.
INSTALL_METHOD = os.environ.get("TILORA_INSTALL_METHOD", "")


def _channel(value: str) -> str:
    """Normalize a channel name to edge or stable.

    docker-compose.prod.yml passes its image tag (`TILORA_VERSION`) here:
    `edge` and one exact edge build (`sha-<commit>`) are edge; anything else
    — latest, stable, a pinned vX.Y.Z — is the stable channel.
    """
    value = value.strip().lower()
    return "edge" if value == "edge" or value.startswith("sha-") else "stable"


# See the module docstring.
CHANNEL = _channel(os.environ.get("TILORA_CHANNEL", ""))

# Repo root — one level above BACKEND_ROOT (which is backend/).  Used by
# run_update() to locate the git checkout and frontend directory.
INSTALL_DIR = BACKEND_ROOT.parent

# Populated by `check_for_update`; kept as the last-known-good result if a
# check fails, rather than resetting to "no update" on a transient error.
# `compare` is GitHub's status of the running commit against the latest
# release ("identical", "ahead", "behind" or "diverged"), None if unknown.
_latest: dict[str, Any] = {"latest_version": None, "release_url": None, "compare": None, "ahead_by": 0}

# Tracks the state of an in-progress in-place update (native installs only).
# `running` is True from the moment run_update() starts until it finishes
# (either by completing the restart or by erroring out).  `error` holds the
# last failure message so the UI can surface it.
_update_state: dict[str, Any] = {"running": False, "error": None}


def _git_output(*args: str) -> str:
    """stdout of a quick read-only git command in a native checkout, "" on any failure."""
    if INSTALL_METHOD != "native":
        return ""
    try:
        result = subprocess.run(
            ["git", "-C", str(INSTALL_DIR), *args],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except OSError, subprocess.SubprocessError:
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


@functools.cache
def _current_commit_sha() -> str:
    """Full commit SHA of the running code, or "" if unknown.

    Docker images get it as TILORA_COMMIT at build time (there's no .git in
    the image, and promotion retags the edge build, so it stays right on
    every channel); native installs are a git checkout, so ask git once.
    """
    commit = os.environ.get("TILORA_COMMIT", "").strip().lower() or _git_output("rev-parse", "HEAD")
    return commit if _COMMIT_SHA.fullmatch(commit) else ""


def _current_commit() -> str:
    """Short commit SHA for display."""
    return _current_commit_sha()[:7]


@functools.cache
def _described_version() -> str:
    """`git describe` of a native checkout without the leading "v".

    "1.2.0" on a release, "1.2.0-3-gabc1234" three commits past it; "" with
    no git checkout or no release tag yet.  Release candidates don't count.
    """
    described = _git_output("describe", "--tags", "--match", "v[0-9]*.[0-9]*.[0-9]*", "--exclude", "*-*")
    return described.removeprefix("v")


def current_version() -> str:
    """The version of the running code, or "unknown".

    A native checkout knows it from its tags.  A Docker image only knows its
    commit, so the version comes from the last update check: the latest
    release when the image is that release's commit, else the same shape as
    `git describe` ("1.2.0-3-gabc1234") when it is an edge build past it.
    """
    described = _described_version()
    if described:
        return described
    latest = _latest["latest_version"]
    if latest and _latest["compare"] == "identical":
        return latest
    if latest and _latest["compare"] == "ahead":
        return f"{latest}-{_latest['ahead_by']}-g{_current_commit()}"
    return "unknown"


async def check_for_update() -> None:
    repo_api = f"https://api.github.com/repos/{settings.github_repo}"
    headers = {"Accept": "application/vnd.github+json"}
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(f"{repo_api}/releases/latest", headers=headers)
            response.raise_for_status()
            data = response.json()
            tag = data["tag_name"]
            compare: str | None = None
            ahead_by = 0
            commit = _current_commit_sha()
            if commit:
                try:
                    # Only `status` and `ahead_by` are used; per_page=1 keeps
                    # GitHub from sending up to 250 commits with their diffs.
                    response = await client.get(
                        f"{repo_api}/compare/{tag}...{commit}", headers=headers, params={"per_page": 1}
                    )
                    response.raise_for_status()
                    comparison = response.json()
                    compare, ahead_by = comparison["status"], int(comparison.get("ahead_by") or 0)
                except Exception:
                    # E.g. a rate limit, or a local build whose commit was
                    # never pushed to GitHub: the latest release is still
                    # worth showing.  Against the same release, the last
                    # good comparison still holds.
                    logger.warning("Could not compare commit %s with release %s", commit[:7], tag, exc_info=True)
                    if _latest["latest_version"] == tag.lstrip("v"):
                        compare, ahead_by = _latest["compare"], _latest["ahead_by"]
        _latest.update(latest_version=tag.lstrip("v"), release_url=data["html_url"], compare=compare, ahead_by=ahead_by)
    except Exception:
        # Leave the previous result in place — a network blip or GitHub
        # rate limit shouldn't flip the UI back to "no update available".
        logger.exception("Failed to check for updates")


def get_update_status() -> dict[str, Any]:
    return {
        "current_version": current_version(),
        "channel": CHANNEL,
        "commit": _current_commit(),
        "latest_version": _latest["latest_version"],
        # The running commit is older than the latest release, or on a side
        # branch of it.  "ahead" (edge past the release) and "identical" are
        # up to date; with no comparison there's nothing to say.
        "update_available": _latest["compare"] in ("behind", "diverged"),
        "release_url": _latest["release_url"],
        "install_method": INSTALL_METHOD,
        "update_running": _update_state["running"],
    }


def newest_release_tag(tags: str) -> str | None:
    """The first stable `vX.Y.Z` tag in `git tag --sort=-v:refname` output."""
    return next((tag for tag in tags.split() if _RELEASE_TAG.fullmatch(tag)), None)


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
    branch.  stable: detach at the newest vX.Y.Z tag (never a vX.Y.Z-rc.N
    release candidate), unless HEAD isn't an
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
    tags = _git("tag", "--list", "v*.*.*", "--sort=-v:refname", timeout=_GIT_MERGE_TIMEOUT_SECONDS).stdout
    tag = newest_release_tag(tags)
    if tag is None:
        raise RuntimeError("No vX.Y.Z release tags found in origin")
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
