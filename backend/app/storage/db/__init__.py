"""SQLite persistence for AI widget run history.

A plain, unpooled sqlite3 connection is enough here: writes happen only
when a scheduled AI job finishes (at most a handful of times a day per
widget), and reads are single-row lookups for a dashboard polled by one
device.

Split into a package: the `CREATE TABLE` script lives in `schema.py` and the
ordered migrations plus their runner in `migrations.py`. Everything is still
reachable as `app.storage.db.<name>`, and `init_db` reads `_SCHEMA`,
`_MIGRATIONS` and `DB_PATH` from this module, so monkeypatching them here
keeps working.
"""

from __future__ import annotations

import contextlib
import json
import sqlite3
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

from app.config import DB_PATH, SECRET_APP_SETTINGS_KEYS
from app.crypto import decrypt, encrypt
from app.storage.db.migrations import (
    _MIGRATIONS,
    _apply_migrations,
    # Re-exported for tests that call single migrations as `db._migration_*`.
    _migration_005_seed_personal_sports_weather_settings,  # noqa: F401
    _migration_015_deduplicate_device_names,  # noqa: F401
    _migration_016_weather_flights_network_scope,  # noqa: F401
    _migration_017_weather_flights_personal_scope,  # noqa: F401
    _migration_018_clean_photos_widget_user_settings,  # noqa: F401
    _migration_019_hash_device_and_session_ids,  # noqa: F401
    _migration_020_remove_packages_widget,  # noqa: F401
    _migration_021_drop_device_layout_scoping,  # noqa: F401
)
from app.storage.db.schema import _SCHEMA

# How long a connection will wait on a lock held by another connection
# (e.g. a concurrent write from a different, independently-scheduled
# APScheduler job) before raising "database is locked", set explicitly via
# sqlite's own busy-handler rather than left to sqlite3.connect()'s implicit
# `timeout=5.0` default. Every call into this module already runs off the
# event loop via `asyncio.to_thread`, so a connection blocked here only ties
# up one thread-pool worker for a bounded span — it never stalls request
# handling directly — so it's safe to wait longer than the 5s default in
# exchange for turning more transient cross-job lock contention into a
# short wait instead of an outright error (which several call sites — e.g.
# the photo index scan's per-chunk write — don't otherwise retry).
_BUSY_TIMEOUT_MS = 10_000


@contextlib.contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    """Opens a connection for exactly the `with` block's duration.

    `sqlite3.Connection` is itself usable as `with conn:`, but its
    `__exit__` only commits/rolls back — it never closes the connection
    (documented stdlib behavior). Every call site in this module already
    writes `with _connect() as conn: ...` expecting
    open + commit-or-rollback + close in one statement, so the fix belongs
    here rather than at each of those sites.
    """
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    # WAL lets reads (the common case here) proceed without waiting on a
    # writer, and NORMAL sync skips an fsync per commit — on the slow SD-card
    # storage a Raspberry Pi typically boots from, that's the difference
    # between a write stalling the event loop for milliseconds vs tens of
    # milliseconds. Safe here since a lost "last commit" on power loss just
    # means re-fetching from the source on next refresh, not data corruption.
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute(f"PRAGMA busy_timeout={_BUSY_TIMEOUT_MS}")
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def ping() -> None:
    """Cheapest possible round-trip through `_connect()` — used by
    /api/health to verify the DB (and, transitively, the shared
    asyncio.to_thread pool nearly every DB call in this app runs on) is
    actually responsive, not just that the process is alive."""
    with _connect() as conn:
        conn.execute("SELECT 1")


def _upsert(conn: sqlite3.Connection, table: str, row: dict[str, Any], key_columns: tuple[str, ...]) -> None:
    """`INSERT INTO table (...) VALUES (...) ON CONFLICT (key_columns) DO
    UPDATE SET ...` for `row`, generically — the same shape hand-copied
    across every settings/preferences table below (widget_settings,
    widget_layout, widget_user_settings, screensaver_settings,
    user_preferences, oauth_tokens, custom_widgets,
    app_settings) before this helper existed. `table` and `key_columns` are
    always caller-supplied literals (never request data), so building SQL
    via f-string here carries no injection risk.
    """
    columns = list(row.keys())
    update_columns = [c for c in columns if c not in key_columns]
    conflict_action = (
        "DO UPDATE SET " + ", ".join(f"{c} = excluded.{c}" for c in update_columns) if update_columns else "DO NOTHING"
    )
    conn.execute(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)}) "
        f"ON CONFLICT ({', '.join(key_columns)}) {conflict_action}",
        [row[c] for c in columns],
    )


def init_db() -> None:
    with _connect() as conn:
        conn.executescript(_SCHEMA)
        _apply_migrations(conn, _MIGRATIONS)


def record_ai_run(widget_id: str, result: dict[str, Any]) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO ai_runs (widget_id, ran_at, result) VALUES (?, ?, ?)",
            (widget_id, datetime.now(UTC).isoformat(), json.dumps(result)),
        )


def latest_ai_run(widget_id: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT ran_at, result FROM ai_runs WHERE widget_id = ? ORDER BY ran_at DESC LIMIT 1",
            (widget_id,),
        ).fetchone()
    if row is None:
        return None
    return {"ran_at": row["ran_at"], **json.loads(row["result"])}


def ai_run_history(widget_id: str, limit: int = 10) -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT ran_at, result FROM ai_runs WHERE widget_id = ? ORDER BY ran_at DESC LIMIT ?",
            (widget_id, limit),
        ).fetchall()
    return [{"ran_at": row["ran_at"], **json.loads(row["result"])} for row in rows]


def record_speedtest_run(
    widget_id: str, download_mbps: float, upload_mbps: float, ping_ms: float, server_name: str
) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO speedtest_runs (widget_id, ran_at, download_mbps, upload_mbps, ping_ms, server_name) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (widget_id, datetime.now(UTC).isoformat(), download_mbps, upload_mbps, ping_ms, server_name),
        )


def latest_speedtest_run(widget_id: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT ran_at, download_mbps, upload_mbps, ping_ms, server_name FROM speedtest_runs "
            "WHERE widget_id = ? ORDER BY ran_at DESC LIMIT 1",
            (widget_id,),
        ).fetchone()
    if row is None:
        return None
    return dict(row)


def speedtest_run_history(widget_id: str, limit: int = 50) -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT ran_at, download_mbps, upload_mbps, ping_ms, server_name FROM speedtest_runs "
            "WHERE widget_id = ? ORDER BY ran_at DESC LIMIT ?",
            (widget_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def record_nasa_apod_fetch(widget_id: str, result: dict[str, Any]) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO nasa_apod_fetches (widget_id, fetched_at, result) VALUES (?, ?, ?)",
            (widget_id, datetime.now(UTC).isoformat(), json.dumps(result)),
        )


def latest_nasa_apod_fetch(widget_id: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT fetched_at, result FROM nasa_apod_fetches WHERE widget_id = ? ORDER BY fetched_at DESC LIMIT 1",
            (widget_id,),
        ).fetchone()
    if row is None:
        return None
    return {"fetched_at": row["fetched_at"], **json.loads(row["result"])}


def record_artificial_analysis_fetch(widget_id: str, result: dict[str, Any]) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO artificial_analysis_fetches (widget_id, fetched_at, result) VALUES (?, ?, ?)",
            (widget_id, datetime.now(UTC).isoformat(), json.dumps(result)),
        )


def latest_artificial_analysis_fetch(widget_id: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT fetched_at, result FROM artificial_analysis_fetches WHERE widget_id = ? "
            "ORDER BY fetched_at DESC LIMIT 1",
            (widget_id,),
        ).fetchone()
    if row is None:
        return None
    return {"fetched_at": row["fetched_at"], **json.loads(row["result"])}


def save_widget_settings(widget_id: str, settings: dict[str, Any]) -> None:
    """Persist a widget's full settings dict, overwriting any prior override.

    Lets settings changed at runtime (e.g. the weather widget's city) survive
    a backend restart without editing dashboard.yaml.
    """
    with _connect() as conn:
        _upsert(conn, "widget_settings", {"widget_id": widget_id, "settings": json.dumps(settings)}, ("widget_id",))


def get_widget_settings(widget_id: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute("SELECT settings FROM widget_settings WHERE widget_id = ?", (widget_id,)).fetchone()
    return None if row is None else json.loads(row["settings"])


def list_widget_settings() -> dict[str, dict[str, Any]]:
    """All widget_settings rows in one query, keyed by widget_id — for
    startup plugin loading, which otherwise calls `get_widget_settings` once
    per configured widget (one connection/query per widget)."""
    with _connect() as conn:
        rows = conn.execute("SELECT widget_id, settings FROM widget_settings").fetchall()
    return {row["widget_id"]: json.loads(row["settings"]) for row in rows}


# Settings keys within a network_integrations row's `settings` blob that get
# Fernet-encrypted per-value before being stored, mirroring
# SECRET_APP_SETTINGS_KEYS' whole-row encryption for app_settings — see
# app.crypto. Fixed across every integration type: only Jellyfin uses
# api_key, but reusing one constant keeps save/get_network_integration
# type-agnostic rather than needing a per-type secret-key table.
NETWORK_INTEGRATION_SECRET_KEYS = ("password", "api_key")


def _encrypt_network_integration_settings(settings: dict[str, Any]) -> dict[str, Any]:
    return {k: (encrypt(v) if k in NETWORK_INTEGRATION_SECRET_KEYS and v else v) for k, v in settings.items()}


def _decrypt_network_integration_settings(settings: dict[str, Any]) -> dict[str, Any]:
    return {k: (decrypt(v) if k in NETWORK_INTEGRATION_SECRET_KEYS and v else v) for k, v in settings.items()}


def save_network_integration(id: str, type_: str, name: str, settings: dict[str, Any]) -> None:
    """Create or overwrite a network integration row (its full settings, not a partial merge — callers merge first)."""
    stored = _encrypt_network_integration_settings(settings)
    with _connect() as conn:
        _upsert(
            conn,
            "network_integrations",
            {"id": id, "type": type_, "name": name, "settings": json.dumps(stored)},
            ("id",),
        )


def get_network_integration(id: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute("SELECT id, type, name, settings FROM network_integrations WHERE id = ?", (id,)).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"],
        "type": row["type"],
        "name": row["name"],
        "settings": _decrypt_network_integration_settings(json.loads(row["settings"])),
    }


def list_network_integrations(type_: str | None = None) -> list[dict[str, Any]]:
    with _connect() as conn:
        if type_ is None:
            rows = conn.execute("SELECT id, type, name, settings FROM network_integrations").fetchall()
        else:
            rows = conn.execute(
                "SELECT id, type, name, settings FROM network_integrations WHERE type = ?", (type_,)
            ).fetchall()
    return [
        {
            "id": row["id"],
            "type": row["type"],
            "name": row["name"],
            "settings": _decrypt_network_integration_settings(json.loads(row["settings"])),
        }
        for row in rows
    ]


def delete_network_integration(id: str) -> None:
    with _connect() as conn:
        conn.execute("DELETE FROM network_integrations WHERE id = ?", (id,))


def save_widget_layout(user_id: str, breakpoint: str, widget_id: str, layout: dict[str, Any]) -> None:
    """Persist a widget's grid position for a given (user, breakpoint), overwriting any prior override.

    Lets drag-to-rearrange edits made from the dashboard survive a backend
    restart without editing dashboard.yaml, the same way `save_widget_settings`
    does for runtime settings changes. Scoped per user — see CONTRIBUTING.md —
    so rearranging never touches another household member's arrangement, and
    follows that user to every screen they use at the same breakpoint.
    """
    save_widget_layouts([(user_id, breakpoint, widget_id, layout)])


def save_widget_layouts(entries: list[tuple[str, str, str, dict[str, Any]]]) -> None:
    """Batched `save_widget_layout` — one connection/transaction for the
    whole list instead of one per entry, for callers persisting an entire
    layout (e.g. a drag-to-rearrange save covering every widget on screen)."""
    with _connect() as conn:
        for user_id, breakpoint, widget_id, layout in entries:
            _upsert(
                conn,
                "widget_layout",
                {
                    "user_id": user_id,
                    "breakpoint": breakpoint,
                    "widget_id": widget_id,
                    "layout": json.dumps(layout),
                },
                ("user_id", "breakpoint", "widget_id"),
            )


def get_widget_layout(user_id: str, breakpoint: str, widget_id: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT layout FROM widget_layout WHERE user_id = ? AND breakpoint = ? AND widget_id = ?",
            (user_id, breakpoint, widget_id),
        ).fetchone()
    return None if row is None else json.loads(row["layout"])


def list_widget_layouts(user_id: str, breakpoint: str) -> dict[str, dict[str, Any]]:
    """All layout overrides for a (user, breakpoint), keyed by widget_id.

    One query for the whole dashboard list rather than one per widget.
    """
    with _connect() as conn:
        rows = conn.execute(
            "SELECT widget_id, layout FROM widget_layout WHERE user_id = ? AND breakpoint = ?",
            (user_id, breakpoint),
        ).fetchall()
    return {row["widget_id"]: json.loads(row["layout"]) for row in rows}


_DEFAULT_SCREENSAVER_SETTINGS: dict[str, Any] = {
    "enabled": False,
    "idle_timeout_seconds": 300,
    "rotation_interval_seconds": 25,
    "widget_ids": [],
    "text_animation_style": "marquee",
    "led_color": "#ff8a00",
    "text_pause_seconds": 8,
    "flipboard_pattern": "top_to_bottom",
    "screensaver_font_family": "default",
    "screensaver_font_scale": 1.0,
    "marquee_speed": 1.0,
}


def get_screensaver_settings(user_id: str, device_id: str) -> dict[str, Any]:
    """A (user, device)'s screensaver settings, defaults filled in for anything unset.

    Same shape as `get_user_preferences`: defaults live here so callers (and
    a brand-new row) never have to special-case a missing key.
    """
    with _connect() as conn:
        row = conn.execute(
            "SELECT settings FROM screensaver_settings WHERE user_id = ? AND device_id = ?",
            (user_id, device_id),
        ).fetchone()
    overrides = json.loads(row["settings"]) if row else {}
    return {**_DEFAULT_SCREENSAVER_SETTINGS, **overrides}


def save_screensaver_settings(user_id: str, device_id: str, overrides: dict[str, Any]) -> dict[str, Any]:
    """Merge `overrides` onto a (user, device)'s stored screensaver settings and persist the result.

    Same merge-upsert shape as `save_user_preferences` — lets the API layer
    send a partial PATCH body without first reading the current value.
    """
    merged = {**get_screensaver_settings(user_id, device_id), **overrides}
    with _connect() as conn:
        _upsert(
            conn,
            "screensaver_settings",
            {"user_id": user_id, "device_id": device_id, "settings": json.dumps(merged)},
            ("user_id", "device_id"),
        )
    return merged


def save_widget_user_settings(user_id: str, widget_id: str, settings: dict[str, Any]) -> None:
    """Persist a (user, widget) settings override, overwriting any prior one.

    Same overwrite-upsert shape as `save_widget_settings`, but scoped to a
    single household member — for "personal"-scope plugins (RSS, calendar)
    where the same widget_id should render different content per user.
    """
    with _connect() as conn:
        _upsert(
            conn,
            "widget_user_settings",
            {"user_id": user_id, "widget_id": widget_id, "settings": json.dumps(settings)},
            ("user_id", "widget_id"),
        )


def get_widget_user_settings(user_id: str, widget_id: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT settings FROM widget_user_settings WHERE user_id = ? AND widget_id = ?",
            (user_id, widget_id),
        ).fetchone()
    return None if row is None else json.loads(row["settings"])


def delete_widget_user_settings_for_widget(widget_id: str) -> None:
    """Drop every user's settings override for a widget that's been removed."""
    with _connect() as conn:
        conn.execute("DELETE FROM widget_user_settings WHERE widget_id = ?", (widget_id,))


def begin_photo_index_scan(widget_id: str, user_id: str = "") -> int:
    """Mints a new generation tag for a background photo-index scan of
    (widget_id, user_id) — user_id is the '' shared-index sentinel for every
    provider except icloud_private, where it's the household member whose
    private library this particular scan is for (see
    PhotosPlugin._photo_index_user_id). Every chunk upserted during this scan
    must use this generation so `finish_photo_index_scan` can identify (and
    delete) rows left over from a previous scan.

    Uses the monotonic clock at nanosecond resolution rather than
    millisecond-truncated wall-clock time — two scans of a small photo
    source can legitimately complete within the same millisecond (more so
    now that WAL mode makes each write faster), and a collision here would
    make `finish_photo_index_scan` treat the newer scan's own rows as
    leftovers from the older one, deleting nothing stale.
    """
    return time.monotonic_ns()


def upsert_photo_index_chunk(
    widget_id: str, generation: int, photo_ids: list[str], start_position: int, user_id: str = ""
) -> None:
    """Upserts one chunk of photo_ids (already in enumeration order) for an
    in-progress (widget_id, user_id) scan. Safe to call multiple times per
    scan — each call is its own committed transaction, so a concurrent
    reader only ever sees a growing superset of the previous good index,
    never a truncated one.
    """
    with _connect() as conn:
        conn.executemany(
            "INSERT INTO photo_index (widget_id, user_id, photo_id, position, generation) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT (widget_id, user_id, photo_id) DO UPDATE SET "
            "position = excluded.position, generation = excluded.generation",
            [
                (widget_id, user_id, photo_id, start_position + offset, generation)
                for offset, photo_id in enumerate(photo_ids)
            ],
        )


def finish_photo_index_scan(widget_id: str, generation: int, user_id: str = "") -> None:
    """Drops any (widget_id, user_id) photo_index row not written by
    `generation` (i.e. photos removed from the source since the last scan),
    then marks the scan as successful.
    """
    with _connect() as conn:
        conn.execute(
            "DELETE FROM photo_index WHERE widget_id = ? AND user_id = ? AND generation != ?",
            (widget_id, user_id, generation),
        )
        conn.execute(
            "INSERT INTO photo_index_meta (widget_id, user_id, generation, updated_at, status, last_error) "
            "VALUES (?, ?, ?, ?, 'ok', NULL) "
            "ON CONFLICT (widget_id, user_id) DO UPDATE SET generation = excluded.generation, "
            "updated_at = excluded.updated_at, status = 'ok', last_error = NULL",
            (widget_id, user_id, generation, datetime.now(UTC).isoformat()),
        )


def mark_photo_index_scan_failed(widget_id: str, error: str, user_id: str = "") -> None:
    """Records a failed (widget_id, user_id) scan without touching
    photo_index rows, so the previous good index (if any) keeps serving reads.
    """
    with _connect() as conn:
        conn.execute(
            "INSERT INTO photo_index_meta (widget_id, user_id, generation, updated_at, status, last_error) "
            "VALUES (?, ?, 0, ?, 'error', ?) "
            "ON CONFLICT (widget_id, user_id) DO UPDATE SET updated_at = excluded.updated_at, "
            "status = 'error', last_error = excluded.last_error",
            (widget_id, user_id, datetime.now(UTC).isoformat(), error),
        )


def photo_index_photo_ids(widget_id: str, user_id: str = "") -> list[str]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT photo_id FROM photo_index WHERE widget_id = ? AND user_id = ? ORDER BY position ASC",
            (widget_id, user_id),
        ).fetchall()
    return [row["photo_id"] for row in rows]


def photo_index_status(widget_id: str, user_id: str = "") -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT widget_id, generation, updated_at, status, last_error FROM photo_index_meta "
            "WHERE widget_id = ? AND user_id = ?",
            (widget_id, user_id),
        ).fetchone()
    return None if row is None else dict(row)


def get_app_settings() -> dict[str, str]:
    """Runtime overrides for global app config (AI provider keys, timezone, ...).

    Layered on top of the `.env`-backed `Settings` defaults, the same way
    `get_widget_settings` overrides `dashboard.yaml` — see
    `app.config.effective_settings`.
    """
    with _connect() as conn:
        rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
    return {
        row["key"]: (decrypt(row["value"]) if row["key"] in SECRET_APP_SETTINGS_KEYS else row["value"]) for row in rows
    }


def create_alert(widget_id: str, message: str, severity: str, expires_in_minutes: int | None = None) -> dict[str, Any]:
    created_at = datetime.now(UTC)
    expires_at = (
        (created_at + timedelta(minutes=expires_in_minutes)).isoformat() if expires_in_minutes is not None else None
    )
    with _connect() as conn:
        cursor = conn.execute(
            "INSERT INTO alerts (widget_id, severity, message, created_at, expires_at, dismissed) "
            "VALUES (?, ?, ?, ?, ?, 0)",
            (widget_id, severity, message, created_at.isoformat(), expires_at),
        )
        alert_id = cursor.lastrowid
    return {
        "id": alert_id,
        "widget_id": widget_id,
        "severity": severity,
        "message": message,
        "created_at": created_at.isoformat(),
        "expires_at": expires_at,
        "dismissed": False,
    }


def list_active_alerts(widget_id: str) -> list[dict[str, Any]]:
    """Alerts for `widget_id` that haven't been dismissed or expired, newest first."""
    now = datetime.now(UTC).isoformat()
    with _connect() as conn:
        rows = conn.execute(
            "SELECT id, widget_id, severity, message, created_at, expires_at, dismissed FROM alerts "
            "WHERE widget_id = ? AND dismissed = 0 AND (expires_at IS NULL OR expires_at > ?) "
            "ORDER BY created_at DESC",
            (widget_id, now),
        ).fetchall()
    return [dict(row) | {"dismissed": bool(row["dismissed"])} for row in rows]


def get_alert(alert_id: int) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT id, widget_id, severity, message, created_at, expires_at, dismissed FROM alerts WHERE id = ?",
            (alert_id,),
        ).fetchone()
    return None if row is None else dict(row) | {"dismissed": bool(row["dismissed"])}


def dismiss_alert(alert_id: int) -> None:
    with _connect() as conn:
        conn.execute("UPDATE alerts SET dismissed = 1 WHERE id = ?", (alert_id,))


def has_seen_severe_weather_alert(widget_id: str, alert_key: str) -> bool:
    with _connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM severe_weather_seen WHERE widget_id = ? AND alert_key = ?",
            (widget_id, alert_key),
        ).fetchone()
    return row is not None


def mark_severe_weather_alert_seen(widget_id: str, alert_key: str) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO severe_weather_seen (widget_id, alert_key, first_seen_at) VALUES (?, ?, ?)",
            (widget_id, alert_key, datetime.now(UTC).isoformat()),
        )


_CHORE_COLUMNS = "id, widget_id, user_id, text, completed, created_at, completed_at"


def add_chore(widget_id: str, user_id: str, text: str) -> dict[str, Any]:
    created_at = datetime.now(UTC).isoformat()
    with _connect() as conn:
        cursor = conn.execute(
            "INSERT INTO chores (widget_id, user_id, text, completed, created_at, completed_at) "
            "VALUES (?, ?, ?, 0, ?, NULL)",
            (widget_id, user_id, text, created_at),
        )
        chore_id = cursor.lastrowid
    return {
        "id": chore_id,
        "widget_id": widget_id,
        "user_id": user_id,
        "text": text,
        "completed": False,
        "created_at": created_at,
        "completed_at": None,
    }


def list_chores(widget_id: str, user_id: str) -> list[dict[str, Any]]:
    """A user's items on `widget_id`'s list, open items first, oldest first within each group."""
    with _connect() as conn:
        rows = conn.execute(
            f"SELECT {_CHORE_COLUMNS} FROM chores WHERE widget_id = ? AND user_id = ? "
            "ORDER BY completed ASC, created_at ASC",
            (widget_id, user_id),
        ).fetchall()
    return [dict(row) | {"completed": bool(row["completed"])} for row in rows]


def complete_chore(chore_id: int, user_id: str) -> dict[str, Any] | None:
    """Toggle a chore's completed state, scoped to `user_id` so one user can't toggle another's item.

    Returns the updated row, or None if no chore with that id belongs to this user.
    """
    with _connect() as conn:
        row = conn.execute(
            f"SELECT {_CHORE_COLUMNS} FROM chores WHERE id = ? AND user_id = ?", (chore_id, user_id)
        ).fetchone()
        if row is None:
            return None
        if bool(row["completed"]):
            conn.execute(
                "UPDATE chores SET completed = 0, completed_at = NULL WHERE id = ? AND user_id = ?",
                (chore_id, user_id),
            )
        else:
            completed_at = datetime.now(UTC).isoformat()
            conn.execute(
                "UPDATE chores SET completed = 1, completed_at = ? WHERE id = ? AND user_id = ?",
                (completed_at, chore_id, user_id),
            )
        row = conn.execute(f"SELECT {_CHORE_COLUMNS} FROM chores WHERE id = ?", (chore_id,)).fetchone()
    return dict(row) | {"completed": bool(row["completed"])}


def remove_chore(chore_id: int, user_id: str) -> dict[str, Any] | None:
    """Delete a chore, scoped to `user_id`. Returns the deleted row, or None if not found/not owned."""
    with _connect() as conn:
        row = conn.execute(
            f"SELECT {_CHORE_COLUMNS} FROM chores WHERE id = ? AND user_id = ?", (chore_id, user_id)
        ).fetchone()
        if row is None:
            return None
        conn.execute("DELETE FROM chores WHERE id = ?", (chore_id,))
    return dict(row) | {"completed": bool(row["completed"])}


_SHOPPING_COLUMNS = "id, widget_id, text, checked, added_by, checked_by, created_at, checked_at"


def add_shopping_item(widget_id: str, text: str, added_by: str) -> dict[str, Any]:
    created_at = datetime.now(UTC).isoformat()
    with _connect() as conn:
        cursor = conn.execute(
            "INSERT INTO shopping_items (widget_id, text, checked, added_by, checked_by, created_at, checked_at) "
            "VALUES (?, ?, 0, ?, NULL, ?, NULL)",
            (widget_id, text, added_by, created_at),
        )
        item_id = cursor.lastrowid
    return {
        "id": item_id,
        "widget_id": widget_id,
        "text": text,
        "checked": False,
        "added_by": added_by,
        "checked_by": None,
        "created_at": created_at,
        "checked_at": None,
    }


def list_shopping_items(widget_id: str) -> list[dict[str, Any]]:
    """A widget's shared list, unchecked items first, oldest first within each group."""
    with _connect() as conn:
        rows = conn.execute(
            f"SELECT {_SHOPPING_COLUMNS} FROM shopping_items WHERE widget_id = ? ORDER BY checked ASC, created_at ASC",
            (widget_id,),
        ).fetchall()
    return [dict(row) | {"checked": bool(row["checked"])} for row in rows]


def check_shopping_item(item_id: int, checked_by: str) -> dict[str, Any] | None:
    """Toggle a shopping item's checked state. Returns the updated row, or None if not found."""
    with _connect() as conn:
        row = conn.execute(f"SELECT {_SHOPPING_COLUMNS} FROM shopping_items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            return None
        if bool(row["checked"]):
            conn.execute(
                "UPDATE shopping_items SET checked = 0, checked_by = NULL, checked_at = NULL WHERE id = ?",
                (item_id,),
            )
        else:
            checked_at = datetime.now(UTC).isoformat()
            conn.execute(
                "UPDATE shopping_items SET checked = 1, checked_by = ?, checked_at = ? WHERE id = ?",
                (checked_by, checked_at, item_id),
            )
        row = conn.execute(f"SELECT {_SHOPPING_COLUMNS} FROM shopping_items WHERE id = ?", (item_id,)).fetchone()
    return dict(row) | {"checked": bool(row["checked"])}


def remove_shopping_item(item_id: int) -> dict[str, Any] | None:
    """Delete a shopping item. Returns the deleted row, or None if not found."""
    with _connect() as conn:
        row = conn.execute(f"SELECT {_SHOPPING_COLUMNS} FROM shopping_items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            return None
        conn.execute("DELETE FROM shopping_items WHERE id = ?", (item_id,))
    return dict(row) | {"checked": bool(row["checked"])}


_RSS_FEED_COLUMNS = "id, user_id, url, name, item_limit, created_at"


def add_rss_feed(user_id: str, url: str, name: str | None, item_limit: int = 10) -> dict[str, Any]:
    """Add a feed to a user's catalog. Adding a URL already in that user's
    catalog is idempotent — it returns the existing entry unchanged rather
    than erroring or duplicating it, since the (user_id, url) unique
    constraint makes "add" and "get-or-create" the same operation here."""
    created_at = datetime.now(UTC).isoformat()
    with _connect() as conn:
        conn.execute(
            "INSERT INTO rss_feeds (user_id, url, name, item_limit, created_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT (user_id, url) DO NOTHING",
            (user_id, url, name, item_limit, created_at),
        )
        row = conn.execute(
            f"SELECT {_RSS_FEED_COLUMNS} FROM rss_feeds WHERE user_id = ? AND url = ?", (user_id, url)
        ).fetchone()
    return dict(row)


def list_rss_feeds(user_id: str) -> list[dict[str, Any]]:
    """A user's whole feed catalog, oldest first."""
    with _connect() as conn:
        rows = conn.execute(
            f"SELECT {_RSS_FEED_COLUMNS} FROM rss_feeds WHERE user_id = ? ORDER BY created_at ASC", (user_id,)
        ).fetchall()
    return [dict(row) for row in rows]


def get_rss_feeds(user_id: str, feed_ids: list[int]) -> list[dict[str, Any]]:
    """The subset of `feed_ids` that belong to this user, in catalog order.
    Ids that don't exist or belong to someone else are silently dropped —
    used to resolve a tile's selected feeds, where a since-deleted feed
    should just mean one fewer group rather than an error."""
    if not feed_ids:
        return []
    placeholders = ",".join("?" * len(feed_ids))
    with _connect() as conn:
        rows = conn.execute(
            f"SELECT {_RSS_FEED_COLUMNS} FROM rss_feeds WHERE user_id = ? AND id IN ({placeholders}) "
            "ORDER BY created_at ASC",
            (user_id, *feed_ids),
        ).fetchall()
    return [dict(row) for row in rows]


def update_rss_feed(user_id: str, feed_id: int, name: str | None, item_limit: int) -> dict[str, Any] | None:
    with _connect() as conn:
        cursor = conn.execute(
            "UPDATE rss_feeds SET name = ?, item_limit = ? WHERE id = ? AND user_id = ?",
            (name, item_limit, feed_id, user_id),
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute(f"SELECT {_RSS_FEED_COLUMNS} FROM rss_feeds WHERE id = ?", (feed_id,)).fetchone()
    return dict(row)


def delete_rss_feed(user_id: str, feed_id: int) -> None:
    with _connect() as conn:
        conn.execute("DELETE FROM rss_feeds WHERE id = ? AND user_id = ?", (feed_id, user_id))


# Keys within a user_credentials row's `credentials` blob that get
# Fernet-encrypted per-value before being stored — same mechanism as
# NETWORK_INTEGRATION_SECRET_KEYS above, just for the per-user analogue.
USER_CREDENTIAL_SECRET_KEYS = ("password",)


def _encrypt_user_credentials(credentials: dict[str, Any]) -> dict[str, Any]:
    return {k: (encrypt(v) if k in USER_CREDENTIAL_SECRET_KEYS and v else v) for k, v in credentials.items()}


def _decrypt_user_credentials(credentials: dict[str, Any]) -> dict[str, Any]:
    return {k: (decrypt(v) if k in USER_CREDENTIAL_SECRET_KEYS and v else v) for k, v in credentials.items()}


def save_user_credentials(user_id: str, provider: str, credentials: dict[str, Any]) -> None:
    """Create or overwrite a user's credentials for `provider` (its full value, not a partial merge)."""
    stored = _encrypt_user_credentials(credentials)
    with _connect() as conn:
        _upsert(
            conn,
            "user_credentials",
            {"user_id": user_id, "provider": provider, "credentials": json.dumps(stored)},
            ("user_id", "provider"),
        )


def get_user_credentials(user_id: str, provider: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT credentials FROM user_credentials WHERE user_id = ? AND provider = ?", (user_id, provider)
        ).fetchone()
    return None if row is None else _decrypt_user_credentials(json.loads(row["credentials"]))


def delete_user_credentials(user_id: str, provider: str) -> None:
    with _connect() as conn:
        conn.execute("DELETE FROM user_credentials WHERE user_id = ? AND provider = ?", (user_id, provider))


def list_user_ids_with_credentials(provider: str) -> list[str]:
    """Every user who has connected a `provider` credential — used by the
    background photo indexer to fan out one scan per household member with
    an icloud_private connection, instead of a single shared scan.
    """
    with _connect() as conn:
        rows = conn.execute("SELECT user_id FROM user_credentials WHERE provider = ?", (provider,)).fetchall()
    return [row["user_id"] for row in rows]


def save_oauth_tokens(
    provider: str, refresh_token: str, access_token: str | None = None, expires_at: str | None = None
) -> None:
    with _connect() as conn:
        _upsert(
            conn,
            "oauth_tokens",
            {
                "provider": provider,
                "refresh_token": refresh_token,
                "access_token": access_token,
                "expires_at": expires_at,
            },
            ("provider",),
        )


def get_oauth_tokens(provider: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT provider, refresh_token, access_token, expires_at FROM oauth_tokens WHERE provider = ?",
            (provider,),
        ).fetchone()
    return None if row is None else dict(row)


def save_oauth_access_token(provider: str, access_token: str, expires_at: str) -> None:
    """Update the cached access token for a provider whose refresh token is already stored."""
    with _connect() as conn:
        conn.execute(
            "UPDATE oauth_tokens SET access_token = ?, expires_at = ? WHERE provider = ?",
            (access_token, expires_at, provider),
        )


def save_custom_widget(
    widget_id: str,
    type_: str,
    layout: dict[str, Any],
    tab: str | None,
    owner_user_id: str | None = None,
) -> None:
    """Persist a widget added via the UI (no dashboard.yaml entry to live in).

    A widget added through `POST /api/widgets` always passes owner_user_id —
    private to the user who created it, or the user an admin assigned it to
    (see app.api.widgets.add_widget). The None default exists only for
    migration/test convenience representing the legacy pre-ownership,
    visible-to-everyone case (see the custom_widgets table comment).
    """
    with _connect() as conn:
        _upsert(
            conn,
            "custom_widgets",
            {
                "id": widget_id,
                "type": type_,
                "layout": json.dumps(layout),
                "tab": tab,
                "owner_user_id": owner_user_id,
            },
            ("id",),
        )


def delete_custom_widget(widget_id: str) -> None:
    with _connect() as conn:
        conn.execute("DELETE FROM custom_widgets WHERE id = ?", (widget_id,))


def list_custom_widgets() -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute("SELECT id, type, layout, tab, owner_user_id FROM custom_widgets ORDER BY rowid").fetchall()
    return [
        {
            "id": row["id"],
            "type": row["type"],
            "layout": json.loads(row["layout"]),
            "tab": row["tab"],
            "owner_user_id": row["owner_user_id"],
        }
        for row in rows
    ]


def save_widget_custom_name(widget_id: str, name: str) -> None:
    with _connect() as conn:
        _upsert(conn, "widget_custom_names", {"widget_id": widget_id, "custom_name": name}, ("widget_id",))


def clear_widget_custom_name(widget_id: str) -> None:
    with _connect() as conn:
        conn.execute("DELETE FROM widget_custom_names WHERE widget_id = ?", (widget_id,))


def list_widget_custom_names() -> dict[str, str]:
    with _connect() as conn:
        rows = conn.execute("SELECT widget_id, custom_name FROM widget_custom_names").fetchall()
    return {row["widget_id"]: row["custom_name"] for row in rows}


def hide_widget(user_id: str, widget_id: str) -> None:
    """Hide a shared/legacy-global widget from just this user's own widget list, on every device.

    Not a delete — the widget still exists and is still visible to everyone
    else. See app.api.widgets.remove_widget for when this is used instead of
    an actual delete.
    """
    with _connect() as conn:
        conn.execute(
            "INSERT INTO hidden_widget_ids (user_id, widget_id) VALUES (?, ?) "
            "ON CONFLICT (user_id, widget_id) DO NOTHING",
            (user_id, widget_id),
        )


def hidden_widget_ids(user_id: str) -> set[str]:
    with _connect() as conn:
        rows = conn.execute("SELECT widget_id FROM hidden_widget_ids WHERE user_id = ?", (user_id,)).fetchall()
    return {row["widget_id"] for row in rows}


def delete_hidden_widget_ids_for_widget(widget_id: str) -> None:
    """Drop every user's hidden-state for a widget that's been fully deleted."""
    with _connect() as conn:
        conn.execute("DELETE FROM hidden_widget_ids WHERE widget_id = ?", (widget_id,))


def save_app_settings(overrides: dict[str, str | None]) -> None:
    """Upsert app setting overrides; a `None` value clears that key.

    Values for SECRET_APP_SETTINGS_KEYS (API keys, OAuth secrets, CalDAV/
    iCloud passwords) are encrypted before hitting disk — see app.crypto.
    """
    with _connect() as conn:
        for key, value in overrides.items():
            if value is None:
                conn.execute("DELETE FROM app_settings WHERE key = ?", (key,))
            else:
                stored = encrypt(value) if key in SECRET_APP_SETTINGS_KEYS else value
                _upsert(conn, "app_settings", {"key": key, "value": stored}, ("key",))


# --- Users, devices, sessions, preferences -------------------------------
#
# No FK constraints here, matching the rest of this schema (no table in
# `_SCHEMA` uses one, and `_connect()` never sets `PRAGMA foreign_keys=ON`).
# Cascades on delete are driven by the two registries below instead of a
# hand-written DELETE per table in delete_user/delete_device — a new
# per-user or per-device table only needs a tuple added here, rather than
# relying on whoever adds that table to remember to also go edit these two
# functions (easy to miss, and nothing would catch it if they did).

_USER_SCOPED_TABLES: tuple[tuple[str, str], ...] = (
    ("sessions", "user_id"),
    ("widget_layout", "user_id"),
    ("widget_user_settings", "user_id"),
    ("screensaver_settings", "user_id"),
    ("user_preferences", "user_id"),
    ("hidden_widget_ids", "user_id"),
    ("user_credentials", "user_id"),
    # A user's own chores, on any Chores tile.
    ("chores", "user_id"),
    ("rss_feeds", "user_id"),
    # icloud_private indexes are stored under the owning user's id; shared
    # indexes use user_id '' and so are never matched here.
    ("photo_index", "user_id"),
    ("photo_index_meta", "user_id"),
)

_DEVICE_SCOPED_TABLES: tuple[tuple[str, str], ...] = (
    ("sessions", "device_id"),
    ("screensaver_settings", "device_id"),
)

# Every row that belongs to one widget instance, removed together by
# purge_widget_rows when a UI-added tile is deleted. `alerts` rows are keyed
# by the Alert tile that shows them (severe-weather alerts go to the Alert
# tile's id, not the Weather tile's), so purging a Weather tile leaves them
# alone, and purging an Alert tile drops alerts nobody could see any more.
# tests/test_db_scoped_tables.py fails if a table gains a widget_id/user_id
# column without being listed here, in _USER_SCOPED_TABLES, or on its
# allowlist.
_WIDGET_SCOPED_TABLES: tuple[tuple[str, str], ...] = (
    ("custom_widgets", "id"),
    ("widget_settings", "widget_id"),
    ("widget_custom_names", "widget_id"),
    ("widget_layout", "widget_id"),
    ("widget_user_settings", "widget_id"),
    ("hidden_widget_ids", "widget_id"),
    ("photo_index", "widget_id"),
    ("photo_index_meta", "widget_id"),
    ("ai_runs", "widget_id"),
    ("speedtest_runs", "widget_id"),
    ("nasa_apod_fetches", "widget_id"),
    ("artificial_analysis_fetches", "widget_id"),
    ("chores", "widget_id"),
    ("shopping_items", "widget_id"),
    ("alerts", "widget_id"),
    ("severe_weather_seen", "widget_id"),
)


def purge_widget_rows(widget_id: str) -> None:
    """Delete every stored row of one widget in a single transaction, so a
    failure partway through leaves the widget intact rather than half-deleted."""
    with _connect() as conn:
        for table, column in _WIDGET_SCOPED_TABLES:
            conn.execute(f"DELETE FROM {table} WHERE {column} = ?", (widget_id,))


def create_user(
    id: str,
    name: str,
    avatar: str | None,
    pin_hash: str | None,
    pin_salt: str | None,
    pin_iterations: int | None,
    created_at: str,
    role: str = "member",
) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO users (id, name, avatar, pin_hash, pin_salt, pin_iterations, created_at, role) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (id, name, avatar, pin_hash, pin_salt, pin_iterations, created_at, role),
        )


def get_user(user_id: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return None if row is None else dict(row)


def list_users() -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM users ORDER BY created_at ASC").fetchall()
    return [dict(row) for row in rows]


def update_user(user_id: str, **fields: Any) -> None:
    if not fields:
        return
    columns = ", ".join(f"{key} = ?" for key in fields)
    with _connect() as conn:
        conn.execute(f"UPDATE users SET {columns} WHERE id = ?", (*fields.values(), user_id))


def delete_user(user_id: str) -> None:
    with _connect() as conn:
        for table, column in _USER_SCOPED_TABLES:
            conn.execute(f"DELETE FROM {table} WHERE {column} = ?", (user_id,))
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))


def create_device(id: str, name: str, created_at: str, last_seen_at: str) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO devices (id, name, created_at, last_seen_at) VALUES (?, ?, ?, ?)",
            (id, name, created_at, last_seen_at),
        )


def get_device(device_id: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
    return None if row is None else dict(row)


def list_devices() -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM devices ORDER BY created_at ASC").fetchall()
    return [dict(row) for row in rows]


def update_device(device_id: str, **fields: Any) -> None:
    if not fields:
        return
    columns = ", ".join(f"{key} = ?" for key in fields)
    with _connect() as conn:
        conn.execute(f"UPDATE devices SET {columns} WHERE id = ?", (*fields.values(), device_id))


def touch_device(device_id: str, last_seen_at: str) -> None:
    with _connect() as conn:
        conn.execute("UPDATE devices SET last_seen_at = ? WHERE id = ?", (last_seen_at, device_id))


def delete_device(device_id: str) -> None:
    with _connect() as conn:
        for table, column in _DEVICE_SCOPED_TABLES:
            conn.execute(f"DELETE FROM {table} WHERE {column} = ?", (device_id,))
        conn.execute("DELETE FROM devices WHERE id = ?", (device_id,))


def create_session(id: str, user_id: str, device_id: str, created_at: str, expires_at: str) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO sessions (id, user_id, device_id, created_at, expires_at) VALUES (?, ?, ?, ?, ?)",
            (id, user_id, device_id, created_at, expires_at),
        )


def get_session(session_id: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return None if row is None else dict(row)


def delete_session(session_id: str) -> None:
    with _connect() as conn:
        conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))


def delete_expired_sessions(now: str) -> None:
    with _connect() as conn:
        conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))


_DEFAULT_PREFERENCES: dict[str, Any] = {
    "theme": "dark",
    "voice_provider": "browser",
    "voice_id": "",
    "voice_name": "",
    "locale": "en",
    "location": None,
    "always_on_mic": False,
}


def get_user_preferences(user_id: str) -> dict[str, Any]:
    with _connect() as conn:
        row = conn.execute("SELECT preferences FROM user_preferences WHERE user_id = ?", (user_id,)).fetchone()
    overrides = json.loads(row["preferences"]) if row else {}
    return {**_DEFAULT_PREFERENCES, **overrides}


def save_user_preferences(user_id: str, overrides: dict[str, Any]) -> dict[str, Any]:
    """Merge `overrides` onto the user's stored preferences and persist the result."""
    merged = {**get_user_preferences(user_id), **overrides}
    with _connect() as conn:
        _upsert(conn, "user_preferences", {"user_id": user_id, "preferences": json.dumps(merged)}, ("user_id",))
    return merged


def get_tile_report_stats() -> dict[str, dict[str, Any]]:
    """Aggregate per-widget database metrics for the tile reporting page."""
    with _connect() as conn:
        chores_rows = conn.execute(
            "SELECT widget_id, COUNT(*) as total, SUM(CASE WHEN completed = 0 THEN 1 ELSE 0 END) as active "
            "FROM chores GROUP BY widget_id"
        ).fetchall()
        shopping_rows = conn.execute(
            "SELECT widget_id, COUNT(*) as total, SUM(CASE WHEN checked = 0 THEN 1 ELSE 0 END) as active "
            "FROM shopping_items GROUP BY widget_id"
        ).fetchall()
        alerts_rows = conn.execute(
            "SELECT widget_id, COUNT(*) as active FROM alerts WHERE dismissed = 0 GROUP BY widget_id"
        ).fetchall()
        photo_rows = conn.execute("SELECT widget_id, COUNT(*) as total FROM photo_index GROUP BY widget_id").fetchall()
        custom_settings = {row["widget_id"] for row in conn.execute("SELECT widget_id FROM widget_settings").fetchall()}
        user_settings = {
            row["widget_id"] for row in conn.execute("SELECT DISTINCT widget_id FROM widget_user_settings").fetchall()
        }
        layout_overrides = {
            row["widget_id"] for row in conn.execute("SELECT DISTINCT widget_id FROM widget_layout").fetchall()
        }

    all_ids: set[str] = (
        {r["widget_id"] for r in chores_rows}
        | {r["widget_id"] for r in shopping_rows}
        | {r["widget_id"] for r in alerts_rows}
        | {r["widget_id"] for r in photo_rows}
        | custom_settings
        | user_settings
        | layout_overrides
    )

    chores_map = {r["widget_id"]: {"total": r["total"], "active": r["active"]} for r in chores_rows}
    shopping_map = {r["widget_id"]: {"total": r["total"], "active": r["active"]} for r in shopping_rows}
    alerts_map = {r["widget_id"]: r["active"] for r in alerts_rows}
    photo_map = {r["widget_id"]: r["total"] for r in photo_rows}

    result: dict[str, dict[str, Any]] = {}
    for wid in all_ids:
        chores_info = chores_map.get(wid, {"total": 0, "active": 0})
        shopping_info = shopping_map.get(wid, {"total": 0, "active": 0})
        result[wid] = {
            "chores_active": chores_info["active"],
            "chores_total": chores_info["total"],
            "shopping_active": shopping_info["active"],
            "shopping_total": shopping_info["total"],
            "alerts_active": alerts_map.get(wid, 0),
            "photos_count": photo_map.get(wid, 0),
            "has_custom_settings": wid in custom_settings,
            "has_user_settings": wid in user_settings,
            "has_layout_overrides": wid in layout_overrides,
        }
    return result
