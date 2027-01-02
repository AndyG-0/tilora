from __future__ import annotations

import subprocess
from unittest.mock import Mock

import httpx
import pytest
import respx

from app import update_check
from app.config import settings
from app.update_check import check_for_update, get_update_status, run_update

REPO_API = f"https://api.github.com/repos/{settings.github_repo}"
RELEASE_URL = f"{REPO_API}/releases/latest"
COMMIT = "abc1234def5678abc1234def5678abc1234def56"


def _release(tag: str = "v1.1.0") -> httpx.Response:
    return httpx.Response(200, json={"tag_name": tag, "html_url": f"https://github.com/x/releases/tag/{tag}"})


def _compare(status: str, ahead_by: int = 0) -> httpx.Response:
    return httpx.Response(200, json={"status": status, "ahead_by": ahead_by, "behind_by": 0})


@pytest.fixture(autouse=True)
def _reset_latest(monkeypatch):
    # A Docker-style install with a known commit and no git checkout.
    monkeypatch.setattr(update_check, "INSTALL_METHOD", "")
    monkeypatch.setenv("TILORA_COMMIT", COMMIT)
    update_check._current_commit_sha.cache_clear()
    update_check._described_version.cache_clear()
    update_check._latest.update(latest_version=None, release_url=None, compare=None, ahead_by=0)
    yield
    update_check._current_commit_sha.cache_clear()
    update_check._described_version.cache_clear()
    update_check._latest.update(latest_version=None, release_url=None, compare=None, ahead_by=0)


def test_no_check_yet_reports_no_update():
    status = get_update_status()

    assert status == {
        "current_version": "unknown",
        "channel": update_check.CHANNEL,
        "commit": "abc1234",
        "latest_version": None,
        "update_available": False,
        "release_url": None,
        "install_method": "",
        "update_running": False,
    }


@respx.mock
async def test_commit_behind_the_latest_release_marks_update_available():
    respx.get(RELEASE_URL).mock(return_value=_release("v1.1.0"))
    compare = respx.get(f"{REPO_API}/compare/v1.1.0...{COMMIT}").mock(return_value=_compare("behind"))

    await check_for_update()
    status = get_update_status()

    assert compare.called
    assert status["latest_version"] == "1.1.0"
    assert status["update_available"] is True
    assert status["release_url"] == "https://github.com/x/releases/tag/v1.1.0"
    # Behind the latest release, a Docker image can't tell which older one it is.
    assert status["current_version"] == "unknown"


@respx.mock
async def test_commit_on_a_side_branch_of_the_release_marks_update_available():
    respx.get(RELEASE_URL).mock(return_value=_release())
    respx.get(f"{REPO_API}/compare/v1.1.0...{COMMIT}").mock(return_value=_compare("diverged", 2))

    await check_for_update()

    assert get_update_status()["update_available"] is True


@respx.mock
async def test_the_release_commit_itself_is_up_to_date_and_takes_its_version():
    respx.get(RELEASE_URL).mock(return_value=_release("v1.1.0"))
    respx.get(f"{REPO_API}/compare/v1.1.0...{COMMIT}").mock(return_value=_compare("identical"))

    await check_for_update()
    status = get_update_status()

    assert status["update_available"] is False
    assert status["current_version"] == "1.1.0"


@respx.mock
async def test_an_edge_build_past_the_release_is_up_to_date_and_described_like_git():
    respx.get(RELEASE_URL).mock(return_value=_release("v1.1.0"))
    respx.get(f"{REPO_API}/compare/v1.1.0...{COMMIT}").mock(return_value=_compare("ahead", 3))

    await check_for_update()
    status = get_update_status()

    assert status["update_available"] is False
    assert status["current_version"] == "1.1.0-3-gabc1234"


@respx.mock
async def test_a_failed_comparison_still_reports_the_latest_release():
    respx.get(RELEASE_URL).mock(return_value=_release("v1.1.0"))
    respx.get(f"{REPO_API}/compare/v1.1.0...{COMMIT}").mock(return_value=httpx.Response(404))

    await check_for_update()
    status = get_update_status()

    assert status["latest_version"] == "1.1.0"
    assert status["update_available"] is False


@respx.mock
async def test_without_a_known_commit_nothing_is_compared(monkeypatch):
    monkeypatch.delenv("TILORA_COMMIT")
    update_check._current_commit_sha.cache_clear()
    respx.get(RELEASE_URL).mock(return_value=_release())

    await check_for_update()
    status = get_update_status()

    # respx would raise on the unmocked compare URL; it was never called.
    assert status["latest_version"] == "1.1.0"
    assert status["update_available"] is False
    assert status["commit"] == ""


def test_a_malformed_baked_in_commit_is_ignored(monkeypatch):
    # TILORA_COMMIT ends up in a GitHub API path; only a hex SHA is used.
    monkeypatch.setenv("TILORA_COMMIT", "../../evil")
    update_check._current_commit_sha.cache_clear()

    assert get_update_status()["commit"] == ""


@respx.mock
async def test_failed_check_keeps_previous_result():
    update_check._latest.update(latest_version="1.1.0", release_url="https://x", compare="behind")
    respx.get(RELEASE_URL).mock(return_value=httpx.Response(404))

    await check_for_update()

    status = get_update_status()
    assert status["latest_version"] == "1.1.0"
    assert status["release_url"] == "https://x"
    assert status["update_available"] is True


@respx.mock
async def test_a_failed_comparison_keeps_the_last_one_for_the_same_release():
    # E.g. GitHub's rate limit hitting only the second of the two calls.
    update_check._latest.update(latest_version="1.1.0", release_url="https://x", compare="behind")
    respx.get(RELEASE_URL).mock(return_value=_release("v1.1.0"))
    respx.get(f"{REPO_API}/compare/v1.1.0...{COMMIT}").mock(return_value=httpx.Response(403))

    await check_for_update()

    assert get_update_status()["update_available"] is True


@respx.mock
async def test_a_failed_comparison_against_a_new_release_forgets_the_old_one():
    update_check._latest.update(latest_version="1.0.0", release_url="https://x", compare="identical")
    respx.get(RELEASE_URL).mock(return_value=_release("v1.1.0"))
    respx.get(f"{REPO_API}/compare/v1.1.0...{COMMIT}").mock(return_value=httpx.Response(403))

    await check_for_update()
    status = get_update_status()

    assert status["latest_version"] == "1.1.0"
    assert status["update_available"] is False
    assert status["current_version"] == "unknown"


@respx.mock
async def test_the_comparison_asks_for_no_commit_list():
    respx.get(RELEASE_URL).mock(return_value=_release("v1.1.0"))
    compare = respx.get(f"{REPO_API}/compare/v1.1.0...{COMMIT}").mock(return_value=_compare("identical"))

    await check_for_update()

    assert compare.calls.last.request.url.params["per_page"] == "1"


@respx.mock
async def test_polls_the_configured_github_repo(monkeypatch):
    monkeypatch.setattr(settings, "github_repo", "someone-else/their-fork")
    route = respx.get("https://api.github.com/repos/someone-else/their-fork/releases/latest").mock(
        return_value=httpx.Response(200, json={"tag_name": "v2.0.0", "html_url": "https://x"})
    )
    respx.get(f"https://api.github.com/repos/someone-else/their-fork/compare/v2.0.0...{COMMIT}").mock(
        return_value=_compare("identical")
    )

    await check_for_update()

    assert route.called


def test_native_checkout_reports_git_describe(monkeypatch):
    monkeypatch.setattr(update_check, "INSTALL_METHOD", "native")
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd[3:])
        return Mock(returncode=0, stdout="v1.2.0-4-gabc1234\n", stderr="")

    monkeypatch.setattr(update_check.subprocess, "run", fake_run)

    assert update_check.current_version() == "1.2.0-4-gabc1234"
    # Release candidates (vX.Y.Z-rc.N) and the moving channel tags never describe a version.
    assert calls == [["describe", "--tags", "--match", "v[0-9]*.[0-9]*.[0-9]*", "--exclude", "*-*"]]


@pytest.mark.parametrize(
    ("value", "channel"),
    [
        ("edge", "edge"),
        (" Edge\n", "edge"),
        ("stable", "stable"),
        ("latest", "stable"),
        ("1.4.0", "stable"),
        ("v1.4.0", "stable"),
        ("sha-0123456789ab", "edge"),
        ("", "stable"),
    ],
)
def test_channel_accepts_the_prod_compose_image_tag(value, channel):
    assert update_check._channel(value) == channel


def test_newest_release_tag_skips_release_candidates_and_channel_tags():
    # `git tag --list 'v*.*.*' --sort=-v:refname` sorts v1.3.0-rc.1 above v1.2.0.
    assert update_check.newest_release_tag("v1.3.0-rc.2\nv1.3.0-rc.1\nv1.2.0\nv1.10.0\n") == "v1.2.0"
    assert update_check.newest_release_tag("v1.3.0-rc.1\n") is None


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


async def test_stable_channel_never_detaches_at_a_release_candidate(fake_run):
    fake_run.tags = "v1.3.0-rc.1\nv1.2.0\n"

    await run_update()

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

    status = get_update_status()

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
    monkeypatch.setattr(update_check, "INSTALL_METHOD", "native")
    monkeypatch.setattr(update_check, "_git_output", lambda *args: "v1.0.0")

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
