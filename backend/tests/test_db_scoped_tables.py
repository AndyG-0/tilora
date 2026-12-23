"""Every table holding per-widget, per-user or per-device rows must be listed
in the registry that deletes them (db._WIDGET_SCOPED_TABLES,
_USER_SCOPED_TABLES, _DEVICE_SCOPED_TABLES), or on the allowlist below with a
reason. A new table with one of those columns then fails here instead of
silently leaving rows behind when its widget, user or device is deleted."""

from __future__ import annotations

import sqlite3

import pytest

from app.storage import db

# (table, column) pairs deliberately left out of the registries.
_ALLOWLIST: dict[tuple[str, str], str] = {
    ("removed_widget_ids", "widget_id"): "legacy table, unread since migration 011",
    ("custom_widgets", "owner_user_id"): (
        "a departing user's tiles are purged whole by app.api.widgets.purge_user_custom_widgets"
    ),
}

_REGISTRIES = {
    "widget_id": db._WIDGET_SCOPED_TABLES,
    "user_id": db._USER_SCOPED_TABLES,
    "owner_user_id": db._USER_SCOPED_TABLES,
    "device_id": db._DEVICE_SCOPED_TABLES,
}


def _schema_columns() -> set[tuple[str, str]]:
    with db._connect() as conn:
        tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        return {
            (table, row["name"])
            for table in tables
            for row in conn.execute(f"PRAGMA table_info({table})")
            if row["name"] in _REGISTRIES
        }


def test_every_scoped_column_is_registered_or_allowlisted(tmp_db):
    missing = {
        (table, column)
        for table, column in _schema_columns()
        if (table, column) not in _REGISTRIES[column] and (table, column) not in _ALLOWLIST
    }

    assert missing == set()


def test_registries_only_name_existing_columns(tmp_db):
    columns = _schema_columns()
    registered = set(db._WIDGET_SCOPED_TABLES) | set(db._USER_SCOPED_TABLES) | set(db._DEVICE_SCOPED_TABLES)
    # custom_widgets is keyed by its own `id`, which _schema_columns doesn't collect.
    registered.discard(("custom_widgets", "id"))

    assert registered <= columns
    assert set(_ALLOWLIST) <= columns


def test_purge_widget_rows_rolls_back_when_a_delete_fails(tmp_db, monkeypatch):
    db.save_widget_settings("w1", {"a": 1})
    db.save_widget_custom_name("w1", "Mine")
    monkeypatch.setattr(
        db,
        "_WIDGET_SCOPED_TABLES",
        (("widget_settings", "widget_id"), ("no_such_table", "widget_id"), ("widget_custom_names", "widget_id")),
    )

    with pytest.raises(sqlite3.OperationalError):
        db.purge_widget_rows("w1")

    assert db.get_widget_settings("w1") == {"a": 1}
    assert db.list_widget_custom_names() == {"w1": "Mine"}
