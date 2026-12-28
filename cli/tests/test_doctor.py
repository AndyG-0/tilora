from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner

from tilora_cli.commands.doctor import CheckResult, _check_git_sync
from tilora_cli.main import cli
from tilora_cli.paths import resolve_install_paths


def _stub_all_checks(monkeypatch: pytest.MonkeyPatch, status: str) -> None:
    result = CheckResult(status, "stubbed")
    for name in (
        "_check_units",
        "_check_health",
        "_check_tools",
        "_check_hwaccel",
    ):
        monkeypatch.setattr(f"tilora_cli.commands.doctor.{name}", lambda *a, **k: result)
    for name in ("_check_disk", "_check_git_sync", "_check_kiosk_mic_policy"):
        monkeypatch.setattr(f"tilora_cli.commands.doctor.{name}", lambda paths, r=result: r)


def test_doctor_exits_zero_when_all_pass(
    runner: CliRunner, fake_install_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stub_all_checks(monkeypatch, "PASS")

    result = runner.invoke(cli, ["--install-dir", str(fake_install_dir), "doctor"])

    assert result.exit_code == 0
    assert "PASS" in result.output


def test_doctor_exits_nonzero_when_any_fails(
    runner: CliRunner, fake_install_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stub_all_checks(monkeypatch, "PASS")
    monkeypatch.setattr("tilora_cli.commands.doctor._check_health", lambda *a, **k: CheckResult("FAIL", "unreachable"))

    result = runner.invoke(cli, ["--install-dir", str(fake_install_dir), "doctor"])

    assert result.exit_code == 1


def _git_sync_with(monkeypatch: pytest.MonkeyPatch, fake_install_dir: Path, head_tags: str) -> CheckResult:
    def fake_run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["git", "symbolic-ref"]:  # detached: the stable channel
            return subprocess.CompletedProcess(cmd, 1, "", "")
        if cmd[:3] == ["git", "tag", "--list"]:
            return subprocess.CompletedProcess(cmd, 0, "v1.3.0-rc.1\nv1.2.0\nv1.1.0\n", "")
        if cmd[:3] == ["git", "tag", "--points-at"]:
            return subprocess.CompletedProcess(cmd, 0, head_tags, "")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr("tilora_cli.commands.doctor.run", fake_run)
    return _check_git_sync(resolve_install_paths(str(fake_install_dir)))


def test_git_sync_passes_on_the_newest_release_despite_channel_and_rc_tags(
    fake_install_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A promoted release commit carries its rc tag and the moving channel tags too.
    result = _git_sync_with(monkeypatch, fake_install_dir, "stable\ntest\nv1.2.0\nv1.2.0-rc.1\n")

    assert result.status == "PASS", result.message
    assert "v1.2.0" in result.message


def test_git_sync_warns_on_an_older_release(fake_install_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result = _git_sync_with(monkeypatch, fake_install_dir, "v1.1.0\n")

    assert result.status == "WARN"
    assert "v1.2.0" in result.message
