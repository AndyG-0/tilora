from __future__ import annotations

import subprocess
from unittest.mock import Mock

import httpx
import pytest
import respx

from app import update_check
from app.config import settings
from app.update_check import check_for_update, get_update_status, run_update

RELEASE_URL = f"https://api.github.com/repos/{settings.github_repo}/releases/latest"


@pytest.fixture(autouse=True)
def _reset_latest():
    update_check._latest["latest_version"] = None
    update_check._latest["release_url"] = None
    yield
    update_check._latest["latest_version"] = None
    update_check._latest["release_url"] = None


def test_no_check_yet_reports_no_update(monkeypatch):
    monkeypatch.setattr(update_check, "CURRENT_VERSION", "1.0.0")

    status = get_update_status()

    assert status == {
        "current_version": "1.0.0",
        "channel": update_check.CHANNEL,
        "commit": update_check._current_commit(),
        "latest_version": None,
        "update_available": False,
        "release_url": None,
        "install_method": update_check.INSTALL_METHOD,
        "update_running": False,
    }


@respx.mock
async def test_newer_release_marks_update_available(monkeypatch):
    monkeypatch.setattr(update_check, "CURRENT_VERSION", "1.0.0")
    respx.get(RELEASE_URL).mock(
        return_value=httpx.Response(
            200, json={"tag_name": "v1.1.0", "html_url": "https://github.com/x/releases/tag/v1.1.0"}
        )
    )

    await check_for_update()
    status = get_update_status()

    assert status["latest_version"] == "1.1.0"
    assert status["update_available"] is True
    assert status["release_url"] == "https://github.com/x/releases/tag/v1.1.0"


@respx.mock
async def test_same_or_older_release_does_not_mark_update_available(monkeypatch):
    monkeypatch.setattr(update_check, "CURRENT_VERSION", "1.0.0")
    respx.get(RELEASE_URL).mock(return_value=httpx.Response(200, json={"tag_name": "v1.0.0", "html_url": "https://x"}))

    await check_for_update()

    assert get_update_status()["update_available"] is False


@respx.mock
async def test_multi_digit_segments_compare_numerically(monkeypatch):
    monkeypatch.setattr(update_check, "CURRENT_VERSION", "0.9.0")
    respx.get(RELEASE_URL).mock(return_value=httpx.Response(200, json={"tag_name": "v0.10.0", "html_url": "https://x"}))

    await check_for_update()

    assert get_update_status()["update_available"] is True


@respx.mock
async def test_failed_check_keeps_previous_result(monkeypatch):
    monkeypatch.setattr(update_check, "CURRENT_VERSION", "1.0.0")
    update_check._latest["latest_version"] = "1.1.0"
    update_check._latest["release_url"] = "https://x"
    respx.get(RELEASE_URL).mock(return_value=httpx.Response(404))

    await check_for_update()

    status = get_update_status()
    assert status["latest_version"] == "1.1.0"
    assert status["release_url"] == "https://x"


@respx.mock
async def test_polls_the_configured_github_repo(monkeypatch):
    monkeypatch.setattr(settings, "github_repo", "someone-else/their-fork")
    route = respx.get("https://api.github.com/repos/someone-else/their-fork/releases/latest").mock(
        return_value=httpx.Response(200, json={"tag_name": "v2.0.0", "html_url": "https://x"})
    )

    await check_for_update()

    assert route.called


@pytest.fixture(autouse=True)
def _reset_update_state():
    update_check._update_state["running"] = False
    update_check._update_state["error"] = None
    yield
    update_check._update_state["running"] = False
    update_check._update_state["error"] = None


class FakeRun:
    """Records subprocess.run calls; answers the git queries _sync_checkout makes."""

    def __init__(self, tags: str = "v1.2.0\nv1.10.0\n", ancestor_rc: int = 0):
        self.calls: list[tuple[list[str], dict]] = []
        self.tags = tags
        self.ancestor_rc = ancestor_rc

    def __call__(self, cmd, **kwargs):
        self.calls.append((cmd, kwargs))
        if cmd[:1] == ["git"] and "tag" in cmd:
            return Mock(returncode=0, stdout=self.tags, stderr="")
        if cmd[:1] == ["git"] and "merge-base" in cmd:
            return Mock(returncode=self.ancestor_rc, stdout="", stderr="")
        return Mock(returncode=0, stdout="", stderr="")

    def git_args(self) -> list[list[str]]:
        return [cmd[3:] for cmd, _ in self.calls if cmd[:1] == ["git"]]


@pytest.fixture
def fake_run(monkeypatch):
    run = FakeRun()
    monkeypatch.setattr(update_check.subprocess, "run", run)
    monkeypatch.delenv("TILORA_REPOSITORY_REF", raising=False)
    monkeypatch.setattr(update_check, "CHANNEL", "stable")
    return run


async def test_run_update_passes_a_timeout_to_every_subprocess_call(fake_run):
    await run_update()

    assert all("timeout" in kwargs for _, kwargs in fake_run.calls)
    # 4 git calls (fetch, tag, merge-base, checkout) + uv sync, npm ci, npm build, restart
    assert len(fake_run.calls) == 8
    assert fake_run.calls[-1][1]["timeout"] == update_check._RESTART_TIMEOUT_SECONDS
    assert update_check._update_state["error"] is None
    assert update_check._update_state["running"] is False


async def test_stable_channel_detaches_at_the_newest_release_tag(fake_run):
    await run_update()

    assert fake_run.git_args()[:2] == [
        ["fetch", "--quiet", "--tags", "--force", "origin"],
        ["tag", "--list", "v*.*.*", "--sort=-v:refname"],
    ]
    # Takes the first line of git's version sort rather than re-sorting.
    assert ["merge-base", "--is-ancestor", "HEAD", "v1.2.0"] in fake_run.git_args()
    assert fake_run.git_args()[-1] == ["checkout", "--quiet", "--detach", "v1.2.0"]


async def test_stable_channel_stays_put_when_checkout_is_ahead_of_the_release(fake_run):
    fake_run.ancestor_rc = 1

    await run_update()

    assert not any(args[0] == "checkout" for args in fake_run.git_args())
    assert update_check._update_state["error"] is None


async def test_stable_channel_with_no_release_tags_fails_the_update(fake_run):
    fake_run.tags = ""

    await run_update()

    assert update_check._update_state["error"] is not None
    assert not any(cmd[0] != "git" for cmd, _ in fake_run.calls), "must not rebuild after a failed sync"


async def test_edge_channel_fast_forwards_main(fake_run, monkeypatch):
    monkeypatch.setattr(update_check, "CHANNEL", "edge")

    await run_update()

    assert fake_run.git_args() == [
        ["fetch", "--quiet", "origin", "main"],
        ["checkout", "--quiet", "main"],
        ["merge", "--ff-only", "origin/main"],
    ]


async def test_repository_ref_override_wins_over_the_channel(fake_run, monkeypatch):
    monkeypatch.setenv("TILORA_REPOSITORY_REF", "my-branch")

    await run_update()

    assert fake_run.git_args()[0] == ["fetch", "--quiet", "origin", "my-branch"]
    assert fake_run.git_args()[-1] == ["merge", "--ff-only", "origin/my-branch"]


def test_get_update_status_reports_channel_and_baked_in_commit(monkeypatch):
    monkeypatch.setattr(update_check, "CHANNEL", "edge")
    monkeypatch.setenv("TILORA_COMMIT", "abc1234")
    update_check._current_commit.cache_clear()
    try:
        status = get_update_status()
    finally:
        update_check._current_commit.cache_clear()

    assert status["channel"] == "edge"
    assert status["commit"] == "abc1234"


async def test_run_update_handles_a_stalled_step_timing_out(monkeypatch):
    def fake_run(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd=args[0], timeout=kwargs.get("timeout", 0))

    monkeypatch.setattr(update_check.subprocess, "run", fake_run)

    await run_update()

    assert update_check._update_state["error"] == "Update failed — check the service logs for details."
    assert update_check._update_state["running"] is False


def test_get_update_status_includes_install_method(monkeypatch):
    monkeypatch.setattr(update_check, "CURRENT_VERSION", "1.0.0")
    monkeypatch.setattr(update_check, "INSTALL_METHOD", "native")

    status = get_update_status()

    assert status["install_method"] == "native"


def test_get_update_status_includes_update_running_flag():
    update_check._update_state["running"] = True
    try:
        status = get_update_status()
        assert status["update_running"] is True
    finally:
        update_check._update_state["running"] = False


def test_get_update_status_update_running_false_by_default():
    status = get_update_status()
    assert status["update_running"] is False
