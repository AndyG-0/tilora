from __future__ import annotations

from app.storage import db


def _create(user_id="alice", name="Alice", avatar=None, pin_hash=None, pin_salt=None, pin_iterations=None):
    db.create_user(user_id, name, avatar, pin_hash, pin_salt, pin_iterations, "2026-01-01T00:00:00Z")


def test_get_user_returns_none_when_unset(tmp_db):
    assert db.get_user("nope") is None


def test_create_then_get_user_round_trips(tmp_db):
    _create(avatar="cat.png", pin_hash="h", pin_salt="s", pin_iterations=210_000)

    user = db.get_user("alice")

    assert user["id"] == "alice"
    assert user["name"] == "Alice"
    assert user["avatar"] == "cat.png"
    assert user["pin_hash"] == "h"
    assert user["pin_salt"] == "s"
    assert user["pin_iterations"] == 210_000


def test_list_users_is_empty_on_a_fresh_install(tmp_db):
    assert db.list_users() == []


def test_list_users_returns_created_users(tmp_db):
    _create("alice", "Alice")

    ids = {u["id"] for u in db.list_users()}

    assert ids == {"alice"}


def test_update_user_changes_only_given_fields(tmp_db):
    _create()

    db.update_user("alice", name="Alicia")

    user = db.get_user("alice")
    assert user["name"] == "Alicia"
    assert user["avatar"] is None


def test_update_user_with_no_fields_is_a_noop(tmp_db):
    _create()

    db.update_user("alice")

    assert db.get_user("alice")["name"] == "Alice"


def test_delete_user_removes_the_user(tmp_db):
    _create()

    db.delete_user("alice")

    assert db.get_user("alice") is None


def test_delete_user_cascades_sessions_widget_layout_and_preferences(tmp_db):
    _create()
    db.create_device("dev1", "Kitchen", "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z")
    db.create_session("sess1", "alice", "dev1", "2026-01-01T00:00:00Z", "2099-01-01T00:00:00Z")
    db.save_widget_layout("alice", "wide", "clock", {"col": 1, "row": 1, "colSpan": 1, "rowSpan": 1})
    db.hide_widget("alice", "weather")
    db.save_user_preferences("alice", {"theme": "light"})

    db.delete_user("alice")

    assert db.get_session("sess1") is None
    assert db.list_widget_layouts("alice", "wide") == {}
    assert db.hidden_widget_ids("alice") == set()
    assert db.get_user_preferences("alice") == db._DEFAULT_PREFERENCES


def test_delete_user_removes_their_chores_rss_feeds_and_private_photo_index(tmp_db):
    _create("alice", "Alice")
    _create("bob", "Bob")
    db.add_chore("chores", "alice", "Dishes")
    db.add_chore("chores", "bob", "Laundry")
    db.add_rss_feed("alice", "https://example.com/a.xml", "A")
    db.add_rss_feed("bob", "https://example.com/b.xml", "B")
    for user_id in ("alice", "bob", ""):
        generation = db.begin_photo_index_scan("photos", user_id)
        db.upsert_photo_index_chunk("photos", generation, [f"{user_id or 'shared'}.jpg"], 0, user_id)
        db.finish_photo_index_scan("photos", generation, user_id)

    db.delete_user("alice")

    assert db.list_chores("chores", "alice") == []
    assert db.list_rss_feeds("alice") == []
    assert db.photo_index_photo_ids("photos", "alice") == []
    assert db.photo_index_status("photos", "alice") is None
    # Other users' rows and the household-shared index (user_id '') stay.
    assert [c["text"] for c in db.list_chores("chores", "bob")] == ["Laundry"]
    assert [f["url"] for f in db.list_rss_feeds("bob")] == ["https://example.com/b.xml"]
    assert db.photo_index_photo_ids("photos", "bob") == ["bob.jpg"]
    assert db.photo_index_photo_ids("photos", "") == ["shared.jpg"]
