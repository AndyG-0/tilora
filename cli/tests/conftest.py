from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


def git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false"]
        + ["-c", "tag.gpgsign=false", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def fake_install_dir(tmp_path: Path) -> Path:
    install_dir = tmp_path / "tilora"
    (install_dir / "backend" / "config").mkdir(parents=True)
    (install_dir / "frontend").mkdir(parents=True)
    (install_dir / "deploy").mkdir(parents=True)

    (install_dir / "backend" / ".env").write_text("AI_MODEL=gpt-4o\n")
    (install_dir / "frontend" / ".env").write_text("PUBLIC_API_BASE_URL=http://localhost:8000\n")
    (install_dir / "backend" / "config" / "dashboard.yaml").write_text("widgets: []\ntabs: []\n")
    (install_dir / "deploy" / "kiosk.sh").write_text("#!/usr/bin/env bash\necho kiosk\n")

    # A real checkout at release v0.14.1: the installed version comes from its git tags.
    git(install_dir, "init", "--quiet")
    git(install_dir, "add", "--all")
    git(install_dir, "commit", "--quiet", "--message", "Release")
    git(install_dir, "tag", "v0.14.1")

    return install_dir
