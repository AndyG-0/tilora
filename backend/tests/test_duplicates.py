from __future__ import annotations

from typing import Any, ClassVar

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import reports, widgets
from app.auth import get_current_user
from app.plugins.base import Plugin, registry
from app.plugins.duplicates import TileFingerprint, find_duplicate_groups
from app.storage import db

ADMIN_ID = "admin-user"
MEMBER_ID = "member-user"


def _fp(widget_id: str, settings: dict[str, Any] | None = None, **kwargs: Any) -> TileFingerprint:
    defaults: dict[str, Any] = {
        "widget_type": "rss",
        "source": "custom",
        "settings": settings if settings is not None else {"url": "a"},
        "label": "RSS",
        "order": 0,
        "tab": "home",
    }
    defaults.update(kwargs)
    return TileFingerprint(widget_id=widget_id, **defaults)


# --- find_duplicate_groups ---------------------------------------------------


def test_identical_settings_on_same_tab_are_exact():
    groups = find_duplicate_groups([_fp("a", order=1), _fp("b", order=2), _fp("c", {"url": "other"}, label="RSS (x)")])
    assert groups == [
        {"group_id": "exact:a", "kind": "exact", "type": "rss", "tile_ids": ["a", "b"], "suggested_keep_id": "a"}
    ]


def test_title_is_ignored_for_exact_match():
    groups = find_duplicate_groups(
        [_fp("a", {"url": "x", "title": "News"}), _fp("b", {"url": "x", "title": "Headlines"}, label="RSS (H)")]
    )
    assert [g["kind"] for g in groups] == ["exact"]


def test_different_types_never_group():
    assert find_duplicate_groups([_fp("a"), _fp("b", widget_type="date")]) == []


def test_same_settings_on_different_tabs_is_only_likely():
    groups = find_duplicate_groups([_fp("a"), _fp("b", tab="media")])
    assert [(g["kind"], g["tile_ids"]) for g in groups] == [("likely", ["a", "b"])]


def test_same_label_different_settings_is_likely():
    groups = find_duplicate_groups([_fp("a", {"url": "1"}), _fp("b", {"url": "2"})])
    assert [g["kind"] for g in groups] == ["likely"]


def test_personal_tiles_with_user_settings_are_never_exact():
    groups = find_duplicate_groups([_fp("a", comparable=False), _fp("b", comparable=False)])
    assert [g["kind"] for g in groups] == ["likely"]


def test_builtin_is_suggested_keep_over_older_custom():
    groups = find_duplicate_groups([_fp("custom-1", order=5), _fp("yaml", source="builtin", order=9)])
    assert groups[0]["suggested_keep_id"] == "yaml"
    assert groups[0]["tile_ids"] == ["yaml", "custom-1"]


def test_oldest_custom_is_suggested_keep():
    groups = find_duplicate_groups([_fp("newer", order=7), _fp("older", order=3), _fp("mid", order=5)])
    assert groups[0]["tile_ids"] == ["older", "mid", "newer"]


def test_exact_members_are_not_repeated_in_likely_groups():
    groups = find_duplicate_groups([_fp("a"), _fp("b"), _fp("c", tab="media")])
    # a+b are exact; c only links to them, so nothing is left to form a
    # likely group (it surfaces next time, once a/b are deduplicated).
    assert [(g["kind"], g["tile_ids"]) for g in groups] == [("exact", ["a", "b"])]


# --- report + remove-duplicates API -----------------------------------------


class FeedPlugin(Plugin):
    id = "feed"
    name = "Feed"
    refresh_interval_seconds = 300
    default_settings: ClassVar[dict[str, Any]] = {"url": "", "title": ""}

    async def get_summary(self) -> dict[str, Any]:
        return {}

    async def get_detail(self) -> dict[str, Any]:
        return {}


@pytest.fixture
def dashboard_yaml(tmp_path, monkeypatch):
    path = tmp_path / "dashboard.yaml"
    path.write_text(
        """
widgets:
  - id: feed-yaml
    type: rss
    layout: { col: 1, row: 1, colSpan: 1, rowSpan: 1 }
    tab: home
tabs:
  - id: home
    name: Home
"""
    )
    monkeypatch.setattr("app.config.DASHBOARD_CONFIG_PATH", path)
    return path


def _client(user_id: str, role: str) -> TestClient:
    app = FastAPI()
    app.include_router(reports.router)
    app.include_router(widgets.router)
    app.dependency_overrides[get_current_user] = lambda: {"id": user_id, "name": user_id, "role": role}
    return TestClient(app)


def _add_feed(widget_id: str, url: str, owner: str | None = None, *, custom: bool = True) -> None:
    if custom:
        db.save_custom_widget(widget_id, "rss", {"col": 1, "row": 2, "colSpan": 1, "rowSpan": 1}, "home", owner)
        db.save_widget_settings(widget_id, {"url": url, "title": ""})
    registry.register(FeedPlugin({"id": widget_id, "settings": {"url": url, "title": ""}}))


def test_report_includes_duplicate_groups(tmp_db, dashboard_yaml):
    _add_feed("feed-yaml", "https://x", custom=False)
    _add_feed("rss-1", "https://x", ADMIN_ID)
    _add_feed("rss-2", "https://x", ADMIN_ID)

    data = _client(ADMIN_ID, "admin").get("/api/reports/tiles").json()

    assert data["duplicate_groups"] == [
        {
            "group_id": "exact:feed-yaml",
            "kind": "exact",
            "type": "rss",
            "tile_ids": ["feed-yaml", "rss-1", "rss-2"],
            "suggested_keep_id": "feed-yaml",
        }
    ]
    assert data["summary"]["duplicate_groups"] == 1
    assert data["summary"]["duplicate_tiles"] == 3
    assert {t["id"]: t["duplicate_group_id"] for t in data["tiles"]} == dict.fromkeys(
        ["feed-yaml", "rss-1", "rss-2"], "exact:feed-yaml"
    )


def test_member_groups_exclude_other_users_tiles(tmp_db, dashboard_yaml):
    _add_feed("feed-yaml", "https://x", custom=False)
    _add_feed("rss-other", "https://x", "someone-else")

    data = _client(MEMBER_ID, "member").get("/api/reports/tiles").json()

    assert data["duplicate_groups"] == []
    assert "rss-other" not in {t["id"] for t in data["tiles"]}


def test_remove_duplicates_deletes_customs_and_cleans_settings(tmp_db, dashboard_yaml):
    _add_feed("feed-yaml", "https://x", custom=False)
    _add_feed("rss-1", "https://x", ADMIN_ID)
    _add_feed("rss-2", "https://x", ADMIN_ID)

    response = _client(ADMIN_ID, "admin").post(
        "/api/widgets/remove-duplicates", json={"keep_id": "feed-yaml", "remove_ids": ["rss-1", "rss-2"]}
    )

    assert response.status_code == 200
    assert response.json() == {"results": {"rss-1": "ok", "rss-2": "ok"}}
    assert registry.get("rss-1") is None
    assert db.get_widget_settings("rss-1") is None
    assert {w["id"] for w in db.list_custom_widgets()} == set()


def test_remove_duplicates_hides_a_builtin_it_cannot_delete(tmp_db, dashboard_yaml):
    _add_feed("feed-yaml", "https://x", custom=False)
    _add_feed("rss-1", "https://x", ADMIN_ID)

    response = _client(ADMIN_ID, "admin").post(
        "/api/widgets/remove-duplicates", json={"keep_id": "rss-1", "remove_ids": ["feed-yaml"]}
    )

    assert response.json() == {"results": {"feed-yaml": "hidden"}}
    assert db.hidden_widget_ids(ADMIN_ID) == {"feed-yaml"}
    assert registry.get("feed-yaml") is not None


def test_remove_duplicates_rejects_tiles_that_are_not_exact_duplicates(tmp_db, dashboard_yaml):
    _add_feed("feed-yaml", "https://x", custom=False)
    _add_feed("rss-1", "https://x", ADMIN_ID)
    _add_feed("rss-other", "https://different", ADMIN_ID)

    response = _client(ADMIN_ID, "admin").post(
        "/api/widgets/remove-duplicates", json={"keep_id": "feed-yaml", "remove_ids": ["rss-1", "rss-other"]}
    )

    assert response.status_code == 400
    assert registry.get("rss-1") is not None


def test_remove_duplicates_rejects_keeping_a_removed_tile(tmp_db, dashboard_yaml):
    _add_feed("feed-yaml", "https://x", custom=False)
    _add_feed("rss-1", "https://x", ADMIN_ID)

    response = _client(ADMIN_ID, "admin").post(
        "/api/widgets/remove-duplicates", json={"keep_id": "rss-1", "remove_ids": ["rss-1"]}
    )

    assert response.status_code == 400
