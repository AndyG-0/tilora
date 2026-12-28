from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner

from tilora_cli.main import cli


def _ok(*_args, **_kwargs) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")


def test_update_runs_full_sequence(runner: CliRunner, fake_install_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("os.geteuid", lambda: 1000, raising=False)
    monkeypatch.setattr("tilora_cli.commands.update._resolve_uv_binary", lambda: "uv")
    calls: list[list[str]] = []

    def fake_run(args: list[str], **kwargs):
        calls.append(args)
        return _ok()

    monkeypatch.setattr("tilora_cli.commands.update.run", fake_run)
    monkeypatch.setattr("tilora_cli.commands.update.run_streaming", lambda args, **kwargs: 0)
    monkeypatch.setattr("tilora_cli.commands.update.wait_for_health", lambda: None)

    result = runner.invoke(cli, ["--install-dir", str(fake_install_dir), "update", "--channel", "edge"])

    assert result.exit_code == 0, result.output
    assert any("git" in c and "fetch" in c for c in calls)
    assert any("git" in c and "merge" in c for c in calls)
    assert any("uv" in c and "sync" in c for c in calls)
    assert any("npm" in c and "ci" in c for c in calls)
    assert "Updated to v0.14.1 (edge channel)" in result.output


def test_update_refuses_to_run_as_root(
    runner: CliRunner, fake_install_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("os.geteuid", lambda: 0, raising=False)

    result = runner.invoke(cli, ["--install-dir", str(fake_install_dir), "update"])

    assert result.exit_code != 0
    assert "non-root" in result.output


def _git_calls_for(
    runner: CliRunner,
    fake_install_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    *args: str,
    ancestor_rc: int = 0,
    tags: str = "v0.9.0\nv0.10.0\n",
) -> tuple[list[list[str]], str]:
    monkeypatch.setattr("os.geteuid", lambda: 1000, raising=False)
    monkeypatch.setattr("tilora_cli.commands.update._resolve_uv_binary", lambda: "uv")
    monkeypatch.delenv("TILORA_REPOSITORY_REF", raising=False)
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs):
        calls.append(cmd)
        if cmd[:2] == ["git", "tag"]:
            return subprocess.CompletedProcess(cmd, 0, tags, "")
        if cmd[:2] == ["git", "merge-base"]:
            return subprocess.CompletedProcess(cmd, ancestor_rc, "", "")
        return _ok()

    monkeypatch.setattr("tilora_cli.commands.update.run", fake_run)
    monkeypatch.setattr("tilora_cli.commands.update.run_streaming", lambda args, **kwargs: 0)
    monkeypatch.setattr("tilora_cli.commands.update.wait_for_health", lambda: None)

    result = runner.invoke(cli, ["--install-dir", str(fake_install_dir), "update", *args])
    assert result.exit_code == 0, result.output
    return [c[1:] for c in calls if c[0] == "git"], result.output


def test_update_defaults_to_stable_and_detaches_at_first_sorted_tag(
    runner: CliRunner, fake_install_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    git, output = _git_calls_for(runner, fake_install_dir, monkeypatch)

    assert git[-1] == ["checkout", "--quiet", "--detach", "v0.9.0"]
    assert "stable channel" in output


def test_update_stable_never_detaches_at_a_release_candidate(
    runner: CliRunner, fake_install_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # git's version sort puts the test channel's v0.10.0-rc.1 above v0.9.0.
    git, _ = _git_calls_for(runner, fake_install_dir, monkeypatch, tags="v0.10.0-rc.1\nv0.9.0\n")

    assert git[-1] == ["checkout", "--quiet", "--detach", "v0.9.0"]


def test_update_stable_stays_put_when_ahead_of_newest_tag(
    runner: CliRunner, fake_install_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    git, output = _git_calls_for(runner, fake_install_dir, monkeypatch, ancestor_rc=1)

    assert not any(c[0] == "checkout" for c in git)
    assert "staying on it" in output


def test_update_channel_flag_switches_to_edge_and_is_saved(
    runner: CliRunner, fake_install_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    git, _ = _git_calls_for(runner, fake_install_dir, monkeypatch, "--channel", "edge")

    assert git == [
        ["fetch", "--quiet", "origin", "main"],
        ["checkout", "--quiet", "main"],
        ["merge", "--ff-only", "origin/main"],
    ]
    assert "TILORA_CHANNEL=edge" in (fake_install_dir / "backend" / ".env").read_text()


def test_update_uses_channel_saved_in_backend_env(
    runner: CliRunner, fake_install_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (fake_install_dir / "backend" / ".env").write_text("TILORA_CHANNEL=edge\n")

    git, _ = _git_calls_for(runner, fake_install_dir, monkeypatch)

    assert git[0] == ["fetch", "--quiet", "origin", "main"]


def test_update_ref_overrides_channel(
    runner: CliRunner, fake_install_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    git, _ = _git_calls_for(runner, fake_install_dir, monkeypatch, "--ref", "my-branch")

    assert git[-1] == ["merge", "--ff-only", "origin/my-branch"]
