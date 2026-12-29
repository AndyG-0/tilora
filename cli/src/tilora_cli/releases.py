"""Release tags: how the CLI tells which version an install runs.

Versions are git tags made by scripts/release.sh: `vX.Y.Z` stable releases
and `vX.Y.Z-rc.N` test-channel release candidates, plus the moving channel
tags `edge`, `test` and `stable`. Native installs follow stable or edge, so
only plain `vX.Y.Z` tags count here. Same rules as backend/app/update_check.py
and deploy/install.sh/update.sh — keep them in step.
"""

from __future__ import annotations

import re
from pathlib import Path

from tilora_cli.subprocess_utils import run

_RELEASE_TAG = re.compile(r"v\d+\.\d+\.\d+")

# `git tag` arguments that list release tags newest first. The output still
# has release candidates in it: pass it through newest_release_tag().
TAG_LIST_ARGS = ["git", "tag", "--list", "v*.*.*", "--sort=-v:refname"]


def newest_release_tag(tags: str) -> str | None:
    """The first stable `vX.Y.Z` tag in `git tag --sort=-v:refname` output."""
    return next((tag for tag in tags.split() if _RELEASE_TAG.fullmatch(tag)), None)


def describe(install_dir: Path) -> str:
    """`git describe` of the checkout: "v1.2.0" on a release, "v1.2.0-3-gabc1234" past it.

    "unknown" when it isn't a git checkout or has no release tag yet.
    """
    try:
        result = run(
            ["git", "describe", "--tags", "--match", "v[0-9]*.[0-9]*.[0-9]*", "--exclude", "*-*"],
            cwd=install_dir,
            check=False,
        )
    except OSError:  # no git on PATH
        return "unknown"
    return result.stdout.strip() if result.returncode == 0 and result.stdout.strip() else "unknown"
