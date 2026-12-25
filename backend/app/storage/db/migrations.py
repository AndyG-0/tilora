"""Ordered schema migrations and the runner that applies them.

`_MIGRATIONS[n]` upgrades a database from `PRAGMA user_version` n to n + 1.
Append new steps at the end; never edit or reorder a released one.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from app.crypto import decrypt, encrypt

# Schema changes to a table _SCHEMA already created (adding/renaming a
# column, backfilling data) — `CREATE TABLE IF NOT EXISTS` alone only
# handles brand-new tables, not evolving an existing one on an upgrade.
# Append new SQL scripts here in order; each one is a single version step,
# applied at most once and committed atomically (together with its own
# `PRAGMA user_version` bump) by `_apply_migrations` — see that function for
# why script migrations don't need their own BEGIN/COMMIT.

# `widget_layout` gained a (user_id, device_id) dimension for multi-user/
# multi-device support. SQLite can't ALTER a PRIMARY KEY, so this rebuilds
# the table under a temp name and swaps it in. Existing rows (from a
# single-user, single-device install) are re-keyed under a "default"
# user/device id rather than dropped, so an upgrade preserves the live
# dashboard's current layout instead of resetting it. No FK constraints
# anywhere in this schema, so re-keying to an id that may not (yet, or ever)
# have a matching users/devices row is safe — it just means those rows are
# inert until/unless something creates that id.
_MIGRATION_001_USERS_DEVICES = """
CREATE TABLE IF NOT EXISTS widget_layout_new (
    user_id TEXT NOT NULL,
    device_id TEXT NOT NULL,
    widget_id TEXT NOT NULL,
    layout TEXT NOT NULL,
    PRIMARY KEY (user_id, device_id, widget_id)
);

INSERT INTO widget_layout_new (user_id, device_id, widget_id, layout)
SELECT 'default', 'default', widget_id, layout FROM widget_layout;

DROP TABLE widget_layout;
ALTER TABLE widget_layout_new RENAME TO widget_layout;
CREATE INDEX IF NOT EXISTS idx_widget_layout_widget_id ON widget_layout (widget_id);
"""


# Added the `role` column (for admin/member permissions) after `users` had
# already shipped, so unlike migration 001 this can't be folded into
# `_SCHEMA`'s `CREATE TABLE IF NOT EXISTS` — that only handles brand-new
# tables, not a column an already-created table is missing. Needs
# conditional logic a raw SQL script can't express (check column existence,
# count admins), so `_MIGRATIONS`/`_apply_migrations` accept a callable here
# instead of a SQL string. On a fresh install `users` is empty, so this is a
# no-op past adding the column — the resulting zero-admin, zero-user state
# is exactly what should trigger first-run onboarding. On an upgrade with
# existing profiles, promoting the oldest one keeps everyone's access
# working with no manual step.
def _migration_002_user_roles(conn: sqlite3.Connection) -> None:
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(users)")}
    if "role" not in columns:
        conn.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'member'")

    admin_count = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'").fetchone()[0]
    if admin_count == 0:
        oldest = conn.execute("SELECT id FROM users ORDER BY created_at ASC LIMIT 1").fetchone()
        if oldest is not None:
            conn.execute("UPDATE users SET role = 'admin' WHERE id = ?", (oldest["id"],))


_PERSONAL_SCOPE_WIDGET_TYPES = ("rss", "calendar", "calendar_caldav", "calendar_microsoft")


# `rss`/`calendar` moved from global (whole-household) settings to per-user
# settings (see app.plugins.base.Plugin.settings_scope and the
# widget_user_settings table above) — this seeds every existing user with a
# copy of whatever was previously the one shared value, so upgrading doesn't
# silently blank out anyone's feeds/calendar picks. Detects which
# widget_settings rows are personal-scope by widget_id convention: a
# dashboard.yaml-sourced widget keeps the plugin's own id (e.g. "rss"), a
# UI-added one has a generated id whose type is recorded in custom_widgets.
# The original widget_settings row is left in place — nothing reads it for
# these types anymore, but keeping it costs nothing and is an escape hatch if
# this id-based detection ever misses a dashboard.yaml entry with a
# non-default `id:` override.
def _migration_003_seed_personal_widget_settings(conn: sqlite3.Connection) -> None:
    custom_types = {row["id"]: row["type"] for row in conn.execute("SELECT id, type FROM custom_widgets")}
    user_ids = [row["id"] for row in conn.execute("SELECT id FROM users")]
    if not user_ids:
        return

    for row in conn.execute("SELECT widget_id, settings FROM widget_settings").fetchall():
        widget_id = row["widget_id"]
        widget_type = custom_types.get(widget_id, widget_id)
        if widget_type not in _PERSONAL_SCOPE_WIDGET_TYPES:
            continue
        conn.executemany(
            "INSERT INTO widget_user_settings (user_id, widget_id, settings) VALUES (?, ?, ?) "
            "ON CONFLICT (user_id, widget_id) DO NOTHING",
            [(user_id, widget_id, row["settings"]) for user_id in user_ids],
        )


# The `docker` and `podman` plugins were merged into a single `container`
# plugin with an `engine` setting ("docker" | "podman"). dashboard.yaml-
# sourced widgets need no migration: `main.py:load_plugins` merges settings
# as `{**plugin_cls.default_settings, **yaml_settings, **db_overrides}`, and
# the updated dashboard.yaml now supplies `engine` at the yaml layer, which
# any pre-existing `widget_settings` override (saved before `engine`
# existed) simply inherits since it never set that key. UI-added widgets
# have no yaml entry to inherit from, so their `custom_widgets.type` and
# `widget_settings` row are rewritten explicitly here instead.
def _migration_004_merge_container_widgets(conn: sqlite3.Connection) -> None:
    rows = conn.execute("SELECT id, type FROM custom_widgets WHERE type IN ('docker', 'podman')").fetchall()
    for row in rows:
        widget_id, engine = row["id"], row["type"]
        conn.execute("UPDATE custom_widgets SET type = 'container' WHERE id = ?", (widget_id,))
        existing = conn.execute("SELECT settings FROM widget_settings WHERE widget_id = ?", (widget_id,)).fetchone()
        settings = json.loads(existing["settings"]) if existing else {}
        settings.setdefault("engine", engine)
        conn.execute(
            "INSERT INTO widget_settings (widget_id, settings) VALUES (?, ?) "
            "ON CONFLICT (widget_id) DO UPDATE SET settings = excluded.settings",
            (widget_id, json.dumps(settings)),
        )


_SPORTS_WEATHER_PERSONAL_SCOPE_WIDGET_TYPES = ("sports", "weather")


# `sports`/`weather` moved from global (whole-household) settings to per-user
# settings (favorite teams, home location) — same reasoning and mechanics as
# _migration_003_seed_personal_widget_settings above, just for a different
# widget-type list added later. See that migration's comment for the
# widget-id-to-type detection logic this mirrors.
def _migration_005_seed_personal_sports_weather_settings(conn: sqlite3.Connection) -> None:
    custom_types = {row["id"]: row["type"] for row in conn.execute("SELECT id, type FROM custom_widgets")}
    user_ids = [row["id"] for row in conn.execute("SELECT id FROM users")]
    if not user_ids:
        return

    for row in conn.execute("SELECT widget_id, settings FROM widget_settings").fetchall():
        widget_id = row["widget_id"]
        widget_type = custom_types.get(widget_id, widget_id)
        if widget_type not in _SPORTS_WEATHER_PERSONAL_SCOPE_WIDGET_TYPES:
            continue
        conn.executemany(
            "INSERT INTO widget_user_settings (user_id, widget_id, settings) VALUES (?, ?, ?) "
            "ON CONFLICT (user_id, widget_id) DO NOTHING",
            [(user_id, widget_id, row["settings"]) for user_id in user_ids],
        )


# RSS feeds moved out of each tile's own settings into a per-user catalog
# (the `rss_feeds` table above) shared across that same user's RSS tiles —
# see app.plugins.rss.plugin. This seeds the catalog from every existing
# widget_user_settings row's inline `feeds: [{url, name}]` list (RSS has
# been personal-scope since migration 003, so that's the only place old
# feed lists can live) and rewrites the row to reference the new catalog
# entries by id instead, dropping the now-obsolete `feeds`/`item_limit`
# keys (item_limit moved onto each catalog feed, default 10). Detects a
# row's widget type the same way migrations 003/005 do. Safe to run only
# once per row: a row with no `feeds` key (fresh install, or already
# migrated) is skipped rather than re-processed.
def _migration_006_seed_rss_feed_catalog(conn: sqlite3.Connection) -> None:
    custom_types = {row["id"]: row["type"] for row in conn.execute("SELECT id, type FROM custom_widgets")}

    for row in conn.execute("SELECT user_id, widget_id, settings FROM widget_user_settings").fetchall():
        widget_type = custom_types.get(row["widget_id"], row["widget_id"])
        if widget_type != "rss":
            continue

        settings = json.loads(row["settings"])
        feeds = settings.get("feeds")
        if feeds is None:
            continue

        feed_ids = []
        for feed in feeds:
            url = feed.get("url")
            if not url:
                continue
            existing = conn.execute(
                "SELECT id FROM rss_feeds WHERE user_id = ? AND url = ?", (row["user_id"], url)
            ).fetchone()
            if existing is not None:
                feed_ids.append(existing["id"])
                continue
            cursor = conn.execute(
                "INSERT INTO rss_feeds (user_id, url, name, item_limit, created_at) VALUES (?, ?, ?, 10, ?)",
                (row["user_id"], url, feed.get("name"), datetime.now(UTC).isoformat()),
            )
            feed_ids.append(cursor.lastrowid)

        new_settings = {k: v for k, v in settings.items() if k not in ("feeds", "item_limit")}
        new_settings["feed_ids"] = feed_ids
        conn.execute(
            "UPDATE widget_user_settings SET settings = ? WHERE user_id = ? AND widget_id = ?",
            (json.dumps(new_settings), row["user_id"], row["widget_id"]),
        )


# Per-type primary connection field used to pick a winner when more than one
# widget of the same singleton network-integration type exists (today,
# dashboard.yaml has exactly one of each, so this is mostly a safety net):
# the first widget whose effective settings has this field non-empty wins,
# rather than an arbitrary first-seen one that might be an unconfigured stub.
_SINGLETON_PRIMARY_HOST_KEY = {
    "pihole": "host",
    "jellyfin": "host",
    "synology": "host",
    "asus_router": "host",
    "hdhomerun": "tuner_host",
}


# What migration 007 needs from each LAN-device plugin class, frozen here so
# the migration does the same thing on every upgrade no matter how the plugins
# change later. Copied from each class's `network_default_settings` (the
# connection keys and their defaults) and `name` (the integration's display
# name) as they were when the migration was frozen. None of these plugins'
# `default_settings` set a connection key, so they don't affect the result.
# Plugin type -> (display name, connection defaults), in the order the
# migration originally walked them (the plugin registry's order).
_MIGRATION_007_SINGLETON_PLUGINS: dict[str, tuple[str, dict[str, Any]]] = {
    "jellyfin": (
        "Jellyfin",
        {
            "host": "",
            "port": 8096,
            "use_https": False,
            "auth_mode": "api_key",
            "api_key": "",
            "username": "",
            "password": "",
        },
    ),
    "hdhomerun": (
        "HDHomeRun",
        {"tuner_host": "", "tuner_port": 80, "dvr_host": "", "dvr_port": 59090, "epg_url": ""},
    ),
    "pihole": ("Pi-hole", {"host": "", "port": 80, "use_https": False, "password": ""}),
    "synology": ("Synology", {"host": "", "port": 5000, "use_https": False, "username": "", "password": ""}),
    "asus_router": ("Asus Router", {"host": "", "ssh_port": 22, "username": "", "password": ""}),
}
# The container plugin isn't a singleton: each container widget gets its own
# integration, so it's handled separately below.
_MIGRATION_007_CONTAINER_DEFAULTS: dict[str, Any] = {
    "engine": "docker",
    "connection": "socket",
    "socket_path": "/var/run/docker.sock",
    "host": "",
    "port": 2375,
}


# Connection settings (host, port, credentials) for the six LAN-device plugin
# types moved out of per-widget settings into a shared `network_integrations`
# row per physical device, edited once instead of per widget instance (see
# `app.plugins.network_settings`). dashboard.yaml still has these fields
# inline in each widget's `settings:` block at the time this runs (that file
# gets hand-edited separately, after this migration is verified against
# production data) — so, unlike migrations 003/005/006, this one has to read
# dashboard.yaml as well as the DB to find the real values to migrate,
# via the same `load_dashboard_config`/`list_widget_configs` merge
# `main.py:load_plugins` used to do before this refactor. Uses raw SQL
# against the migration's own `conn` throughout rather than the
# save_widget_settings/get_widget_settings/save_network_integration helpers,
# since those each open their own new connection via `_connect()`, which
# would contend with this function's own open migration transaction.
def _migration_007_extract_network_integrations(conn: sqlite3.Connection) -> None:
    from uuid import uuid4

    from app.config import DASHBOARD_CONFIG_PATH, load_dashboard_config
    from app.storage.db import _encrypt_network_integration_settings

    # dashboard.yaml is gitignored (a per-deployment file; docker-entrypoint.sh
    # seeds it from dashboard.example.yaml before the app starts) and doesn't
    # exist yet in a fresh checkout or the CI/test environment. Fall back to
    # no YAML-defined widgets rather than erroring.
    yaml_config = load_dashboard_config() if DASHBOARD_CONFIG_PATH.exists() else {"widgets": []}
    # Deliberately not `app.config.list_widget_configs`/`db.list_custom_widgets`
    # here: both now also select custom_widgets' owner_user_id
    # column, which don't exist yet at this point in a fresh-to-current
    # migration run (added later by migration 010) — and only `id`/`type`/
    # `settings` are needed below anyway. Queried via this migration's own
    # `conn` rather than a second `_connect()`'d connection, consistent with
    # the rest of this function.
    widgets = list(yaml_config.get("widgets", []))
    widgets += [
        {"id": row["id"], "type": row["type"], "settings": {}}
        for row in conn.execute("SELECT id, type FROM custom_widgets")
    ]

    def _db_overrides(widget_id: str) -> dict[str, Any]:
        row = conn.execute("SELECT settings FROM widget_settings WHERE widget_id = ?", (widget_id,)).fetchone()
        return json.loads(row["settings"]) if row else {}

    def _save_widget_settings(widget_id: str, settings: dict[str, Any]) -> None:
        conn.execute(
            "INSERT INTO widget_settings (widget_id, settings) VALUES (?, ?) "
            "ON CONFLICT (widget_id) DO UPDATE SET settings = excluded.settings",
            (widget_id, json.dumps(settings)),
        )

    def _create_integration(id_: str, type_: str, name: str, settings: dict[str, Any]) -> None:
        stored = _encrypt_network_integration_settings(settings)
        conn.execute(
            "INSERT INTO network_integrations (id, type, name, settings) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (id) DO NOTHING",
            (id_, type_, name, json.dumps(stored)),
        )

    # Each singleton plugin's integration type is the same as its plugin type.
    for integration_type, (name, defaults) in _MIGRATION_007_SINGLETON_PLUGINS.items():
        if conn.execute("SELECT id FROM network_integrations WHERE id = ?", (integration_type,)).fetchone():
            continue  # already migrated (or seeded) — leave it alone

        connection_keys = set(defaults.keys())
        entries: list[tuple[str, dict[str, Any]]] = []
        for widget in widgets:
            if widget["type"] != integration_type:
                continue
            effective = {
                **defaults,
                **widget.get("settings", {}),
                **_db_overrides(widget["id"]),
            }
            entries.append((widget["id"], effective))
        if not entries:
            continue  # no widget of this type exists yet — nothing to migrate

        primary_key = _SINGLETON_PRIMARY_HOST_KEY.get(integration_type)
        winner = next((e for _, e in entries if primary_key and e.get(primary_key)), entries[0][1])
        integration_settings = {k: winner.get(k, defaults[k]) for k in connection_keys}
        _create_integration(integration_type, integration_type, name, integration_settings)

        for widget_id, _ in entries:
            overrides = _db_overrides(widget_id)
            if connection_keys & overrides.keys():
                _save_widget_settings(widget_id, {k: v for k, v in overrides.items() if k not in connection_keys})

    connection_keys = set(_MIGRATION_007_CONTAINER_DEFAULTS.keys())
    for widget in widgets:
        if widget["type"] != "container":
            continue
        widget_id = widget["id"]
        overrides = _db_overrides(widget_id)
        if "network_integration_id" in overrides:
            continue  # already migrated
        effective = {
            **_MIGRATION_007_CONTAINER_DEFAULTS,
            **widget.get("settings", {}),
            **overrides,
        }
        integration_settings = {k: effective.get(k, _MIGRATION_007_CONTAINER_DEFAULTS[k]) for k in connection_keys}
        integration_id = f"container-{uuid4().hex[:8]}"
        _create_integration(integration_id, "container", widget_id, integration_settings)
        _save_widget_settings(widget_id, {"network_integration_id": integration_id})


# `widget_layout` moved from a (user_id, device_id) key to (user_id,
# breakpoint): a tile's position is now shared by every device that renders
# at the same viewport class (see the table comment above) instead of being
# re-established from scratch on every new physical device. SQLite can't
# ALTER a PRIMARY KEY, so this rebuilds the table under a temp name and swaps
# it in, same approach as migration 001.
#
# Multiple old device rows for the same (user_id, widget_id) would collide
# under the new key, so this collapses them: one survivor per
# (user_id, widget_id), picked deterministically via MAX(rowid), landing
# under the 'wide' breakpoint. There's no signal anywhere in the old schema
# for which device was wide vs. narrow, and 'wide' (the original 4-column
# kiosk grid) is this app's primary layout concept, so defaulting there
# preserves the live dashboard's arrangement across the upgrade the same way
# migration 001 preserved data rather than resetting it. 'narrow' starts
# empty for existing users — not a regression, since a missing override
# already falls back to the dashboard.yaml default position.
_MIGRATION_008_WIDGET_LAYOUT_BREAKPOINT = """
CREATE TABLE IF NOT EXISTS widget_layout_new (
    user_id TEXT NOT NULL,
    breakpoint TEXT NOT NULL,
    widget_id TEXT NOT NULL,
    layout TEXT NOT NULL,
    PRIMARY KEY (user_id, breakpoint, widget_id)
);

INSERT INTO widget_layout_new (user_id, breakpoint, widget_id, layout)
SELECT user_id, 'wide', widget_id, layout
FROM widget_layout
WHERE rowid IN (SELECT MAX(rowid) FROM widget_layout GROUP BY user_id, widget_id);

DROP TABLE widget_layout;
ALTER TABLE widget_layout_new RENAME TO widget_layout;
CREATE INDEX IF NOT EXISTS idx_widget_layout_widget_id ON widget_layout (widget_id);
"""


# `widget_layout` gained device_id back (see the table comment above):
# migration 008's breakpoint-only keying meant tiles rearranged on one device
# instantly rearranged on every other device at the same viewport class —
# reported as tiles from one device "leaking" onto another. SQLite can't
# ALTER a PRIMARY KEY, so this rebuilds under a temp name and swaps it in,
# same approach as migrations 001/008. Every existing device is seeded with a
# copy of its user's current (pre-migration, shared-by-breakpoint) layout —
# preserves what's actually visible today on every screen rather than
# resetting any of them to dashboard.yaml defaults or picking one device to
# "win" and blanking the rest.
_MIGRATION_009_WIDGET_LAYOUT_DEVICE = """
CREATE TABLE IF NOT EXISTS widget_layout_new (
    user_id TEXT NOT NULL,
    device_id TEXT NOT NULL,
    breakpoint TEXT NOT NULL,
    widget_id TEXT NOT NULL,
    layout TEXT NOT NULL,
    PRIMARY KEY (user_id, device_id, breakpoint, widget_id)
);

INSERT INTO widget_layout_new (user_id, device_id, breakpoint, widget_id, layout)
SELECT wl.user_id, d.id, wl.breakpoint, wl.widget_id, wl.layout
FROM widget_layout wl
CROSS JOIN devices d;

DROP TABLE widget_layout;
ALTER TABLE widget_layout_new RENAME TO widget_layout;
CREATE INDEX IF NOT EXISTS idx_widget_layout_widget_id ON widget_layout (widget_id);
"""


# `custom_widgets` gained owner_user_id/owner_device_id (see the table
# comment above) so a UI-added tile can be private to the (user, device) pair
# that created it instead of appearing for the whole household on every
# screen. No backfill: existing rows stay NULL/NULL, the grandfathered
# visible-to-everyone case — there's no historical owner to recover, and no
# tile that's currently visible somewhere should disappear on upgrade.
def _migration_010_custom_widget_ownership(conn: sqlite3.Connection) -> None:
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(custom_widgets)")}
    if "owner_user_id" not in columns:
        conn.execute("ALTER TABLE custom_widgets ADD COLUMN owner_user_id TEXT")
    if "owner_device_id" not in columns:
        conn.execute("ALTER TABLE custom_widgets ADD COLUMN owner_device_id TEXT")


# Seeds the new per-(user, device) `hidden_widget_ids` table from the old
# global `removed_widget_ids` table, cross-joined against every known (user,
# device) pair — so a widget that was globally hidden before this migration
# stays hidden everywhere immediately after upgrading, rather than
# reappearing on every screen. `removed_widget_ids` itself is left alone
# (nothing reads it anymore) rather than dropped — see that table's comment.
#
# On a database upgrading from before this migration, `hidden_widget_ids`
# was only just created by the current `_SCHEMA` — already in its post-021
# per-user shape (no device_id) — so seed whichever shape is actually there.
def _migration_011_seed_hidden_widget_ids(conn: sqlite3.Connection) -> None:
    removed = [row["widget_id"] for row in conn.execute("SELECT widget_id FROM removed_widget_ids")]
    if not removed:
        return
    user_ids = [row["id"] for row in conn.execute("SELECT id FROM users")]
    if "device_id" not in _table_columns(conn, "hidden_widget_ids"):
        conn.executemany(
            "INSERT INTO hidden_widget_ids (user_id, widget_id) VALUES (?, ?) "
            "ON CONFLICT (user_id, widget_id) DO NOTHING",
            [(user_id, widget_id) for user_id in user_ids for widget_id in removed],
        )
        return
    device_ids = [row["id"] for row in conn.execute("SELECT id FROM devices")]
    conn.executemany(
        "INSERT INTO hidden_widget_ids (user_id, device_id, widget_id) VALUES (?, ?, ?) "
        "ON CONFLICT (user_id, device_id, widget_id) DO NOTHING",
        [(user_id, device_id, widget_id) for user_id in user_ids for device_id in device_ids for widget_id in removed],
    )


# `packages` gained user_id as part of moving package tracking from a single
# household-wide list to a per-user one. Existing untagged rows are
# backfilled to the household admin (the oldest-created one, same "promote
# the oldest" precedent as _migration_002_user_roles) rather than left
# ownerless — an ownerless row would simply become invisible once the
# packages API starts filtering by requesting user, silently dropping
# whatever was already being tracked.
#
# The `packages` table itself (and the Packages widget/plugin) was later
# removed entirely — see _migration_020_remove_packages_widget below — so on
# a fresh install (or one already past that removal) this table never
# exists; guarded as a no-op rather than removed outright, so upgrades from
# any older version still walk every migration in order without erroring on
# a table that predates them.
def _migration_012_packages_user_id(conn: sqlite3.Connection) -> None:
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'packages'").fetchone():
        return
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(packages)")}
    if "user_id" not in columns:
        conn.execute("ALTER TABLE packages ADD COLUMN user_id TEXT")
    admin = conn.execute("SELECT id FROM users WHERE role = 'admin' ORDER BY created_at ASC LIMIT 1").fetchone()
    if admin is not None:
        conn.execute("UPDATE packages SET user_id = ? WHERE user_id IS NULL", (admin["id"],))
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_packages_widget_user ON packages (widget_id, user_id, delivered, eta_date)"
    )


# iCloud Photos moved from one shared admin-configured login (`app_settings`'
# icloud_username/icloud_password) to per-user credentials in the new
# `user_credentials` table (see that table's comment and app.plugins.photos).
# Seeds the admin's personal credential from whatever was previously the one
# global login, so the admin doesn't lose their configured photo library on
# upgrade — every other household member simply starts with no iCloud
# credential of their own, same as a fresh install. Reads/writes app_settings
# via raw SQL against this migration's own `conn` rather than
# get_app_settings/save_app_settings, which each open their own connection
# via `_connect()` and would contend with this function's open transaction
# (same reasoning as _migration_007_extract_network_integrations).
def _migration_013_seed_icloud_user_credentials(conn: sqlite3.Connection) -> None:
    rows = {
        row["key"]: row["value"]
        for row in conn.execute(
            "SELECT key, value FROM app_settings WHERE key IN ('icloud_username', 'icloud_password')"
        )
    }
    username = rows.get("icloud_username")
    if not username:
        return
    admin = conn.execute("SELECT id FROM users WHERE role = 'admin' ORDER BY created_at ASC LIMIT 1").fetchone()
    if admin is None:
        return
    encrypted_password = rows.get("icloud_password")
    password = decrypt(encrypted_password) if encrypted_password else None
    credentials = {"username": username, "password": encrypt(password) if password else None}
    conn.execute(
        "INSERT INTO user_credentials (user_id, provider, credentials) VALUES (?, 'icloud', ?) "
        "ON CONFLICT (user_id, provider) DO NOTHING",
        (admin["id"], json.dumps(credentials)),
    )


# `photo_index`/`photo_index_meta` gained a `user_id` column (see the table
# comment above) so an icloud_private widget indexes each connected household
# member's private library separately instead of one shared scan result
# clobbered by whichever user's background scan ran most recently (plan §7).
# SQLite can't ALTER a PRIMARY KEY, so both tables are rebuilt under a temp
# name and swapped in, same approach as migrations 001/008/009. Every
# existing row is backfilled under the '' shared-index sentinel: correct and
# final for local/icloud_shared/immich widgets (still one library for the
# whole household), and a harmless interim value for icloud_private widgets
# that gets replaced within moments by the real per-user scans the app
# schedules at startup — see app.plugins.photos.indexer.index_photos.
_MIGRATION_014_PHOTO_INDEX_USER_ID = """
CREATE TABLE IF NOT EXISTS photo_index_new (
    widget_id TEXT NOT NULL,
    user_id TEXT NOT NULL DEFAULT '',
    photo_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    generation INTEGER NOT NULL,
    PRIMARY KEY (widget_id, user_id, photo_id)
);

INSERT INTO photo_index_new (widget_id, user_id, photo_id, position, generation)
SELECT widget_id, '', photo_id, position, generation FROM photo_index;

DROP TABLE photo_index;
ALTER TABLE photo_index_new RENAME TO photo_index;
CREATE INDEX IF NOT EXISTS idx_photo_index_widget_user_position ON photo_index (widget_id, user_id, position);

CREATE TABLE IF NOT EXISTS photo_index_meta_new (
    widget_id TEXT NOT NULL,
    user_id TEXT NOT NULL DEFAULT '',
    generation INTEGER NOT NULL,
    updated_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ok',
    last_error TEXT,
    PRIMARY KEY (widget_id, user_id)
);

INSERT INTO photo_index_meta_new (widget_id, user_id, generation, updated_at, status, last_error)
SELECT widget_id, '', generation, updated_at, status, last_error FROM photo_index_meta;

DROP TABLE photo_index_meta;
ALTER TABLE photo_index_meta_new RENAME TO photo_index_meta;
"""


def _migration_015_deduplicate_device_names(conn: sqlite3.Connection) -> None:
    rows = conn.execute("SELECT id, name FROM devices ORDER BY created_at ASC, id ASC").fetchall()
    seen_normalized: set[str] = set()
    for row in rows:
        device_id = row[0]
        name = row[1]
        base_name = name.strip() if name and name.strip() else "New Device"
        normalized = base_name.casefold()
        if normalized not in seen_normalized:
            seen_normalized.add(normalized)
            if base_name != name:
                conn.execute("UPDATE devices SET name = ? WHERE id = ?", (base_name, device_id))
        else:
            counter = 2
            candidate = f"{base_name} {counter}"
            while candidate.casefold() in seen_normalized:
                counter += 1
                candidate = f"{base_name} {counter}"
            seen_normalized.add(candidate.casefold())
            conn.execute("UPDATE devices SET name = ? WHERE id = ?", (candidate, device_id))


def _migration_016_weather_flights_network_scope(conn: sqlite3.Connection) -> None:
    """Migrates personal-scoped weather and flights settings back to network scope.

    Copies each user's configured settings for weather/flights widgets into
    widget_settings (prioritizing the admin user's row, if available) so
    existing deployments keep their configured location on upgrade, and
    cleans up the now-obsolete widget_user_settings rows.
    """
    custom_types = {row[0]: row[1] for row in conn.execute("SELECT id, type FROM custom_widgets")}
    user_roles = {row[0]: row[1] for row in conn.execute("SELECT id, role FROM users")}

    rows = conn.execute("SELECT user_id, widget_id, settings FROM widget_user_settings").fetchall()
    settings_by_widget: dict[str, list[tuple[str, str]]] = {}
    for row in rows:
        user_id, widget_id, settings = row[0], row[1], row[2]
        widget_type = custom_types.get(widget_id, widget_id)
        if widget_type in ("weather", "flights"):
            settings_by_widget.setdefault(widget_id, []).append((user_id, settings))

    for widget_id, user_entries in settings_by_widget.items():
        admin_entry = next((s for u_id, s in user_entries if user_roles.get(u_id) == "admin"), None)
        chosen_settings = admin_entry if admin_entry is not None else user_entries[0][1]

        conn.execute(
            "INSERT INTO widget_settings (widget_id, settings) VALUES (?, ?) "
            "ON CONFLICT (widget_id) DO UPDATE SET settings = excluded.settings",
            (widget_id, chosen_settings),
        )

    for row in rows:
        user_id, widget_id = row[0], row[1]
        widget_type = custom_types.get(widget_id, widget_id)
        if widget_type in ("weather", "flights"):
            conn.execute(
                "DELETE FROM widget_user_settings WHERE user_id = ? AND widget_id = ?",
                (user_id, widget_id),
            )


def _migration_017_weather_flights_personal_scope(conn: sqlite3.Connection) -> None:
    """Migrates weather and flights widget settings to personal user scope.

    Copies existing widget_settings for weather and flights widgets into
    widget_user_settings for all existing users (if not already present), so
    every user retains the configured location on upgrade.
    """
    custom_types = {row[0]: row[1] for row in conn.execute("SELECT id, type FROM custom_widgets")}
    users = [row[0] for row in conn.execute("SELECT id FROM users")]

    settings_rows = conn.execute("SELECT widget_id, settings FROM widget_settings").fetchall()
    for row in settings_rows:
        widget_id, settings = row[0], row[1]
        widget_type = custom_types.get(widget_id, widget_id)
        if widget_type in ("weather", "flights"):
            for user_id in users:
                conn.execute(
                    "INSERT INTO widget_user_settings (user_id, widget_id, settings) VALUES (?, ?, ?) "
                    "ON CONFLICT (user_id, widget_id) DO NOTHING",
                    (user_id, widget_id, settings),
                )


def _migration_018_clean_photos_widget_user_settings(conn: sqlite3.Connection) -> None:
    """PhotosPlugin settings are shared across the household in widget_settings.

    Deletes any legacy widget_user_settings rows for photos widgets so they
    cannot shadow widget_settings changes.
    """
    custom_types = {row[0]: row[1] for row in conn.execute("SELECT id, type FROM custom_widgets")}
    for row in conn.execute("SELECT user_id, widget_id FROM widget_user_settings").fetchall():
        user_id, widget_id = row[0], row[1]
        widget_type = custom_types.get(widget_id, widget_id)
        if widget_type == "photos":
            conn.execute(
                "DELETE FROM widget_user_settings WHERE user_id = ? AND widget_id = ?",
                (user_id, widget_id),
            )


def _migration_019_hash_device_and_session_ids(conn: sqlite3.Connection) -> None:
    """Rehashes devices.id/sessions.id to match app.auth._hash_token.

    A prior release (v0.15.0) started looking up devices/sessions by
    SHA-256(cookie value) instead of the raw cookie value, but shipped
    without this migration — so every row written before that release still
    has its pre-hash raw token as its id, and never matches a lookup again
    (silently "forgetting" the device/session and, for devices, causing a
    duplicate row via re-registration). Since migrations run exactly once,
    every row's id here is still guaranteed to be the raw, pre-hash value.


    The device-id columns it rewrites are a frozen list of what referenced
    devices.id as of v0.15.0, not the live `_DEVICE_SCOPED_TABLES` (which
    later shrank), and each is skipped if it doesn't exist in this
    database: an older database's tables may have been created by the
    current `_SCHEMA` in their post-021 shape, without a device column.
    """

    def _hash(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    device_columns = [
        (table, column)
        for table, column in (
            ("sessions", "device_id"),
            ("widget_device_settings", "device_id"),
            ("screensaver_settings", "device_id"),
            ("widget_layout", "device_id"),
            ("hidden_widget_ids", "device_id"),
            ("custom_widgets", "owner_device_id"),
        )
        if column in _table_columns(conn, table)
    ]
    device_ids = [row[0] for row in conn.execute("SELECT id FROM devices")]
    for old_id in device_ids:
        new_id = _hash(old_id)
        for table, column in device_columns:
            conn.execute(f"UPDATE {table} SET {column} = ? WHERE {column} = ?", (new_id, old_id))
        conn.execute("UPDATE devices SET id = ? WHERE id = ?", (new_id, old_id))

    session_ids = [row[0] for row in conn.execute("SELECT id FROM sessions")]
    for old_id in session_ids:
        conn.execute("UPDATE sessions SET id = ? WHERE id = ?", (_hash(old_id), old_id))


# The Packages widget (17Track integration) was removed — 17Track's free API
# key signup turned out not to accept personal email accounts, making it
# unusable for Tilora's self-hosted, personal audience. Purges every trace of
# any packages widget (the dashboard.yaml default `packages` id, plus any
# UI-added `custom_widgets` of that type) using the same per-widget cleanup
# `app.api.widgets.remove_widget` performs for a normal widget deletion, then
# drops the `packages` tracking-numbers table itself.
def _migration_020_remove_packages_widget(conn: sqlite3.Connection) -> None:
    widget_ids = {"packages"} | {
        row[0] for row in conn.execute("SELECT id FROM custom_widgets WHERE type = 'packages'")
    }
    for widget_id in widget_ids:
        conn.execute("DELETE FROM widget_settings WHERE widget_id = ?", (widget_id,))
        conn.execute("DELETE FROM widget_layout WHERE widget_id = ?", (widget_id,))
        conn.execute("DELETE FROM widget_user_settings WHERE widget_id = ?", (widget_id,))
        # Dropped from _SCHEMA by migration 021, so absent on a fresh install.
        if _table_exists(conn, "widget_device_settings"):
            conn.execute("DELETE FROM widget_device_settings WHERE widget_id = ?", (widget_id,))
        conn.execute("DELETE FROM hidden_widget_ids WHERE widget_id = ?", (widget_id,))
        conn.execute("DELETE FROM widget_custom_names WHERE widget_id = ?", (widget_id,))
    conn.execute("DELETE FROM custom_widgets WHERE type = 'packages'")
    conn.execute("DROP TABLE IF EXISTS packages")


# Layout stops being per-device: `widget_layout` goes from (user, device,
# breakpoint) to (user, breakpoint), `hidden_widget_ids` from (user, device)
# to (user), `custom_widgets` loses owner_device_id, and the unused
# `widget_device_settings` table is dropped. Per-device arrangements were
# too complex to maintain; the responsive breakpoint adapts a user's layout
# to each screen, and a screen that needs its own arrangement uses its own
# profile. Screensaver settings stay per (user, device).
#
# A user with different arrangements on different devices keeps the one
# from their most recently seen device (devices.last_seen_at; a device id
# with no devices row, such as migration 001's 'default', ranks last), for
# layout and hidden tiles alike so the two stay consistent. Rows from their
# other devices are dropped rather than merged per tile, since tiles merged
# from different screens could overlap.
#
# Each step checks the table's current shape first: on a fresh install
# `_SCHEMA` already created the per-user tables, but migration 009 rebuilds
# widget_layout with device_id and migration 010 adds owner_device_id, so
# those two always need collapsing here.
def _migration_021_drop_device_layout_scoping(conn: sqlite3.Connection) -> None:
    layout_has_device = "device_id" in _table_columns(conn, "widget_layout")
    hidden_has_device = "device_id" in _table_columns(conn, "hidden_widget_ids")

    if layout_has_device or hidden_has_device:
        scoped = " UNION ".join(
            f"SELECT user_id, device_id FROM {table}"
            for table, has_device in (("widget_layout", layout_has_device), ("hidden_widget_ids", hidden_has_device))
            if has_device
        )
        conn.execute("DROP TABLE IF EXISTS _winning_device")
        conn.execute(
            f"""
            CREATE TEMP TABLE _winning_device AS
            SELECT user_id, device_id FROM (
                SELECT s.user_id, s.device_id,
                       ROW_NUMBER() OVER (
                           PARTITION BY s.user_id
                           ORDER BY d.last_seen_at IS NULL, d.last_seen_at DESC, s.device_id
                       ) AS rank
                FROM ({scoped}) s
                LEFT JOIN devices d ON d.id = s.device_id
            )
            WHERE rank = 1
            """
        )

    # Statement by statement, not executescript(): that would COMMIT the
    # transaction _apply_migrations opened around this callable migration.
    if layout_has_device:
        conn.execute(
            """
            CREATE TABLE widget_layout_new (
                user_id TEXT NOT NULL,
                breakpoint TEXT NOT NULL,
                widget_id TEXT NOT NULL,
                layout TEXT NOT NULL,
                PRIMARY KEY (user_id, breakpoint, widget_id)
            )
            """
        )
        conn.execute(
            """
            INSERT INTO widget_layout_new (user_id, breakpoint, widget_id, layout)
            SELECT wl.user_id, wl.breakpoint, wl.widget_id, wl.layout
            FROM widget_layout wl
            JOIN _winning_device w ON w.user_id = wl.user_id AND w.device_id = wl.device_id
            """
        )
        conn.execute("DROP TABLE widget_layout")
        conn.execute("ALTER TABLE widget_layout_new RENAME TO widget_layout")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_widget_layout_widget_id ON widget_layout (widget_id)")

    if hidden_has_device:
        conn.execute(
            """
            CREATE TABLE hidden_widget_ids_new (
                user_id TEXT NOT NULL,
                widget_id TEXT NOT NULL,
                PRIMARY KEY (user_id, widget_id)
            )
            """
        )
        conn.execute(
            """
            INSERT INTO hidden_widget_ids_new (user_id, widget_id)
            SELECT h.user_id, h.widget_id
            FROM hidden_widget_ids h
            JOIN _winning_device w ON w.user_id = h.user_id AND w.device_id = h.device_id
            """
        )
        conn.execute("DROP TABLE hidden_widget_ids")
        conn.execute("ALTER TABLE hidden_widget_ids_new RENAME TO hidden_widget_ids")

    if layout_has_device or hidden_has_device:
        conn.execute("DROP TABLE _winning_device")

    if "owner_device_id" in _table_columns(conn, "custom_widgets"):
        conn.execute("ALTER TABLE custom_widgets DROP COLUMN owner_device_id")

    conn.execute("DROP TABLE IF EXISTS widget_device_settings")


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    """Column names of `table` as it exists right now (empty if it doesn't)."""
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone()
    return row is not None


_MIGRATIONS: tuple[str | Callable[[sqlite3.Connection], None], ...] = (
    _MIGRATION_001_USERS_DEVICES,
    _migration_002_user_roles,
    _migration_003_seed_personal_widget_settings,
    _migration_004_merge_container_widgets,
    _migration_005_seed_personal_sports_weather_settings,
    _migration_006_seed_rss_feed_catalog,
    _migration_007_extract_network_integrations,
    _MIGRATION_008_WIDGET_LAYOUT_BREAKPOINT,
    _MIGRATION_009_WIDGET_LAYOUT_DEVICE,
    _migration_010_custom_widget_ownership,
    _migration_011_seed_hidden_widget_ids,
    _migration_012_packages_user_id,
    _migration_013_seed_icloud_user_credentials,
    _MIGRATION_014_PHOTO_INDEX_USER_ID,
    _migration_015_deduplicate_device_names,
    _migration_016_weather_flights_network_scope,
    _migration_017_weather_flights_personal_scope,
    _migration_018_clean_photos_widget_user_settings,
    _migration_019_hash_device_and_session_ids,
    _migration_020_remove_packages_widget,
    _migration_021_drop_device_layout_scoping,
)


def _apply_migrations(
    conn: sqlite3.Connection, migrations: tuple[str | Callable[[sqlite3.Connection], None], ...]
) -> None:
    """Applies each un-run migration as its own atomic unit: that migration's
    writes and its `PRAGMA user_version` bump commit (or roll back) together,
    so a crash mid-migration leaves `user_version` pointing at the last
    migration that actually completed — a retried boot resumes from exactly
    that point instead of re-running (or skipping) one that may not be safe
    to repeat. The old behavior only bumped `user_version` once, after every
    migration in the list had run, so a crash partway through silently
    reverted to "none applied" on the next boot even though some had already
    written (and possibly weren't idempotent to rerun).

    Uses fully manual transaction control (`isolation_level = None`) rather
    than sqlite3's default implicit-BEGIN heuristic, because
    `executescript()` unconditionally issues a COMMIT before it runs —
    wrapping it in a caller-issued `conn.execute("BEGIN")` would just get
    silently committed away. Baking `BEGIN`/`COMMIT` into the script text
    itself (for script migrations) or driving them explicitly around the
    call (for callable migrations) sidesteps that entirely. The script
    branch has no explicit `except`/`ROLLBACK` of its own — if a later
    statement in the script fails, the transaction it opened is left
    pending on `conn`, and it's `init_db`'s enclosing `with _connect() as
    conn:` that rolls it back as the exception propagates out.
    """
    conn.isolation_level = None
    current_version = conn.execute("PRAGMA user_version").fetchone()[0]
    for offset, migration in enumerate(migrations[current_version:]):
        version = current_version + offset + 1
        if callable(migration):
            conn.execute("BEGIN")
            try:
                migration(conn)
                conn.execute(f"PRAGMA user_version = {version}")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            else:
                conn.execute("COMMIT")
        else:
            conn.executescript(f"BEGIN;\n{migration}\nPRAGMA user_version = {version};\nCOMMIT;")
