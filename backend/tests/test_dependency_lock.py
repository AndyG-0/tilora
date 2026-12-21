"""Guards on the resolved dependency set in ``backend/uv.lock``.

The AI widgets talk to litellm, and the tests mock it, so a lock that quietly
resolves an older litellm would pass the suite. Dependabot PR #77 did that: forcing
filelock 4 made the resolver drop litellm to 1.103.7 on Python < 3.14.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
LITELLM_FLOOR = (1, 106, 2)


def _version_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split(".")[:3])


def test_lock_never_resolves_litellm_below_floor():
    lock = tomllib.loads((BACKEND_ROOT / "uv.lock").read_text())
    versions = [pkg["version"] for pkg in lock["package"] if pkg["name"] == "litellm"]

    assert versions, "litellm missing from uv.lock"
    too_old = [v for v in versions if _version_tuple(v) < LITELLM_FLOOR]
    assert not too_old, f"uv.lock resolves litellm {too_old}, below {'.'.join(map(str, LITELLM_FLOOR))}"


def test_pyproject_litellm_floor_matches_guard():
    pyproject = tomllib.loads((BACKEND_ROOT / "pyproject.toml").read_text())
    floor = ".".join(map(str, LITELLM_FLOOR))

    assert f"litellm>={floor}" in pyproject["project"]["dependencies"]
