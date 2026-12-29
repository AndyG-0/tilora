from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner
from conftest import git

from tilora_cli.main import cli
from tilora_cli.paths import InstallDirNotFoundError, resolve_install_paths


def test_resolves_explicit_install_dir(fake_install_dir: Path) -> None:
    paths = resolve_install_paths(str(fake_install_dir))
    assert paths.install_dir == fake_install_dir.resolve()
    assert paths.backend_dir == fake_install_dir.resolve() / "backend"
    assert paths.version == "v0.14.1"


def test_version_past_a_release_ignores_release_candidates_and_channel_tags(fake_install_dir: Path) -> None:
    (fake_install_dir / "deploy" / "kiosk.sh").write_text("#!/usr/bin/env bash\necho changed\n")
    git(fake_install_dir, "commit", "--quiet", "--all", "--message", "Change")
    git(fake_install_dir, "tag", "v0.15.0-rc.1")
    git(fake_install_dir, "tag", "edge")

    version = resolve_install_paths(str(fake_install_dir)).version

    assert version.startswith("v0.14.1-1-g"), version


def test_version_is_unknown_without_a_release_tag(fake_install_dir: Path) -> None:
    git(fake_install_dir, "tag", "--delete", "v0.14.1")

    assert resolve_install_paths(str(fake_install_dir)).version == "unknown"


def test_version_flag_reports_the_install_release(
    runner: CliRunner, fake_install_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TILORA_INSTALL_DIR", str(fake_install_dir))

    result = runner.invoke(cli, ["--version"])

    assert result.exit_code == 0, result.output
    assert result.output == "tilora v0.14.1\n"


def test_version_flag_honours_install_dir(
    runner: CliRunner, fake_install_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TILORA_INSTALL_DIR", str(tmp_path / "nowhere"))

    result = runner.invoke(cli, ["--install-dir", str(fake_install_dir), "--version"])

    assert result.exit_code == 0, result.output
    assert result.output == "tilora v0.14.1\n"


def test_version_flag_without_an_install(runner: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TILORA_INSTALL_DIR", str(tmp_path / "nowhere"))

    result = runner.invoke(cli, ["--version"])

    assert result.exit_code == 0, result.output
    assert "unknown" in result.output


def test_missing_install_dir_raises(tmp_path: Path) -> None:
    with pytest.raises(InstallDirNotFoundError):
        resolve_install_paths(str(tmp_path / "does-not-exist"))


def test_incomplete_install_dir_raises(tmp_path: Path) -> None:
    # Has backend/ but no deploy/ — not a real checkout.
    (tmp_path / "backend").mkdir()
    with pytest.raises(InstallDirNotFoundError):
        resolve_install_paths(str(tmp_path))


def test_env_var_default(fake_install_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TILORA_INSTALL_DIR", str(fake_install_dir))
    paths = resolve_install_paths(None)
    assert paths.install_dir == fake_install_dir.resolve()
