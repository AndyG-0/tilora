"""Frozen copy of `app.storage.db._SCHEMA` as of the v0.17.0 release, the
last schema before migration 021 removed per-device layout scoping.

`_SCHEMA` is always the *current* table shapes, so a test that needs to seed
rows the way an older, not-yet-upgraded database stored them (with device_id
on widget_layout/hidden_widget_ids, custom_widgets.owner_device_id, and the
widget_device_settings table) builds its database from this instead. Never
edit it to track later schema changes: its whole point is to stay what a
v0.17.0 deployment's database actually looks like on disk.
"""

V0_17_0_SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    widget_id TEXT NOT NULL,
    ran_at TEXT NOT NULL,
    result TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ai_runs_widget_id ON ai_runs (widget_id, ran_at DESC);

CREATE TABLE IF NOT EXISTS speedtest_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    widget_id TEXT NOT NULL,
    ran_at TEXT NOT NULL,
    download_mbps REAL NOT NULL,
    upload_mbps REAL NOT NULL,
    ping_ms REAL NOT NULL,
    server_name TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_speedtest_runs_widget_id ON speedtest_runs (widget_id, ran_at DESC);

CREATE TABLE IF NOT EXISTS nasa_apod_fetches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    widget_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    result TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_nasa_apod_fetches_widget_id ON nasa_apod_fetches (widget_id, fetched_at DESC);

CREATE TABLE IF NOT EXISTS artificial_analysis_fetches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    widget_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    result TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_artificial_analysis_fetches_widget_id
    ON artificial_analysis_fetches (widget_id, fetched_at DESC);

CREATE TABLE IF NOT EXISTS chores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    widget_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    text TEXT NOT NULL,
    completed INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_chores_widget_user ON chores (widget_id, user_id, completed, created_at);

CREATE TABLE IF NOT EXISTS shopping_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    widget_id TEXT NOT NULL,
    text TEXT NOT NULL,
    checked INTEGER NOT NULL DEFAULT 0,
    added_by TEXT NOT NULL,
    checked_by TEXT,
    created_at TEXT NOT NULL,
    checked_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_shopping_items_widget ON shopping_items (widget_id, checked, created_at);

CREATE TABLE IF NOT EXISTS widget_settings (
    widget_id TEXT PRIMARY KEY,
    settings TEXT NOT NULL
);

-- User-set override of a widget instance's display name, used to tell
-- apart multiple instances of the same tile type (e.g. two Weather tiles)
-- in places like the AI insights topic list. Keyed by widget_id rather than
-- living on custom_widgets so it also covers dashboard.yaml-defined widgets
-- that never get a custom_widgets row (e.g. the Docker/Podman pair, both
-- type "container"). Row absent means no override — see
-- app.plugins.naming.display_names for the auto-generated fallback.
CREATE TABLE IF NOT EXISTS widget_custom_names (
    widget_id TEXT PRIMARY KEY,
    custom_name TEXT NOT NULL
);

-- One row per physical LAN device (Pi-hole, Jellyfin, Synology, Asus
-- Router, HDHomeRun, and each named Docker/Podman host) shared across every
-- widget instance of that type/host, instead of duplicating connection
-- settings (host/port/credentials) per widget_id the way widget_settings
-- does. Singleton integration types use `id = type` (a direct primary-key
-- lookup, since there's only ever one row); Container is the one
-- multi-instance type, using a generated id, with each Container widget's
-- own widget_settings row carrying a `network_integration_id` reference to
-- pick which row it uses. See app.plugins.network_settings. `settings` is a
-- JSON blob with `password`/`api_key` values Fernet-encrypted per-key (same
-- mechanism as app_settings, see app.crypto), not the whole column.
CREATE TABLE IF NOT EXISTS network_integrations (
    id TEXT PRIMARY KEY,
    type TEXT NOT NULL,
    name TEXT NOT NULL,
    settings TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_network_integrations_type ON network_integrations (type);

-- Keyed by (user, device, breakpoint): tile position/size is a "device
-- settings" concern (see CONTRIBUTING.md's settings-tiers section) scoped to
-- the specific household member using the specific physical screen, so two
-- people sharing a screen — or one person's two screens — never see or
-- clobber each other's arrangement. See migration 008 for the breakpoint-only
-- keying this replaced (that was the direct cause of tiles from one device
-- "leaking" onto another) and migration 009 for how device_id came back.
CREATE TABLE IF NOT EXISTS widget_layout (
    user_id TEXT NOT NULL,
    device_id TEXT NOT NULL,
    breakpoint TEXT NOT NULL,
    widget_id TEXT NOT NULL,
    layout TEXT NOT NULL,
    PRIMARY KEY (user_id, device_id, breakpoint, widget_id)
);
CREATE INDEX IF NOT EXISTS idx_widget_layout_widget_id ON widget_layout (widget_id);

-- Per-(user, device) screensaver configuration (enabled, idle timeout,
-- rotation interval, which widgets to cycle through) — same scoping as
-- widget_layout above, since each household member's idle-screensaver
-- behavior can differ per physical screen they use. One row per pair, not
-- one per widget, so unlike widget_layout there's no widget_id column or
-- per-widget index: the widget id list lives inside the settings blob.
CREATE TABLE IF NOT EXISTS screensaver_settings (
    user_id TEXT NOT NULL,
    device_id TEXT NOT NULL,
    settings TEXT NOT NULL,
    PRIMARY KEY (user_id, device_id)
);

-- Per-user overrides for "personal"-scope plugins (e.g. RSS, calendar) whose
-- content should differ per household member, unlike the shared/global
-- widget_settings table above which backs "network"-scope plugins (NAS,
-- router, ...) that are the same for the whole household. See
-- app.plugins.base.Plugin.settings_scope.
CREATE TABLE IF NOT EXISTS widget_user_settings (
    user_id TEXT NOT NULL,
    widget_id TEXT NOT NULL,
    settings TEXT NOT NULL,
    PRIMARY KEY (user_id, widget_id)
);
CREATE INDEX IF NOT EXISTS idx_widget_user_settings_widget_id ON widget_user_settings (widget_id);

-- Per-device overrides for individual settings keys a plugin marks via
-- Plugin.device_overridable_settings — orthogonal to settings_scope above:
-- a "network"-scope plugin's shared settings still need an admin to change,
-- but a specific field (e.g. Jellyfin's playback_mode) can still be tuned
-- per physical device by any user, since it doesn't touch shared config.
-- Layered on top of the network/personal value, not a replacement for it —
-- an unset device falls back to whatever settings_scope already resolved.
CREATE TABLE IF NOT EXISTS widget_device_settings (
    device_id TEXT NOT NULL,
    widget_id TEXT NOT NULL,
    settings TEXT NOT NULL,
    PRIMARY KEY (device_id, widget_id)
);
CREATE INDEX IF NOT EXISTS idx_widget_device_settings_widget_id ON widget_device_settings (widget_id);

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    avatar TEXT,
    pin_hash TEXT,
    pin_salt TEXT,
    pin_iterations INTEGER,
    created_at TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'member'
);

CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    device_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions (user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_device_id ON sessions (device_id);

CREATE TABLE IF NOT EXISTS user_preferences (
    user_id TEXT PRIMARY KEY,
    preferences TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    widget_id TEXT NOT NULL,
    severity TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT,
    dismissed INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_alerts_widget_id ON alerts (widget_id, created_at DESC);

CREATE TABLE IF NOT EXISTS oauth_tokens (
    provider TEXT PRIMARY KEY,
    refresh_token TEXT NOT NULL,
    access_token TEXT,
    expires_at TEXT
);

-- owner_user_id/owner_device_id are NULL for a widget added before ownership
-- tracking existed (migration 010) — grandfathered as visible to everyone,
-- same as a dashboard.yaml widget, since there's no historical owner to
-- recover and no previously-visible tile should disappear on upgrade. A
-- widget added via the UI after that migration always has both set together:
-- it's private to the (user, device) pair that created it until deleted, per
-- the "widget settings" visibility rules in app.api.widgets.
CREATE TABLE IF NOT EXISTS custom_widgets (
    id TEXT PRIMARY KEY,
    type TEXT NOT NULL,
    layout TEXT NOT NULL,
    tab TEXT,
    owner_user_id TEXT,
    owner_device_id TEXT
);

-- Superseded by hidden_widget_ids below (migration 011 seeds it from this
-- table's contents) — left in place, unread by any code, as a harmless
-- escape hatch rather than dropped outright.
CREATE TABLE IF NOT EXISTS removed_widget_ids (
    widget_id TEXT PRIMARY KEY
);

-- A shared default tile (dashboard.yaml, or a legacy pre-ownership custom
-- widget) hidden from just this (user, device) pair's own widget list —
-- not a delete, since the tile still belongs to/is visible for everyone
-- else. Any logged-in user may hide one for their own screen; this is
-- intentionally not admin-gated (decluttering your own dashboard isn't a
-- shared-state change). See app.api.widgets for how this and
-- owner_user_id/owner_device_id above combine into the visibility rules.
CREATE TABLE IF NOT EXISTS hidden_widget_ids (
    user_id TEXT NOT NULL,
    device_id TEXT NOT NULL,
    widget_id TEXT NOT NULL,
    PRIMARY KEY (user_id, device_id, widget_id)
);

-- `user_id` distinguishes whose library this row belongs to: '' (the
-- default) for a widget-wide shared index (local/icloud_shared/immich, one
-- library for the whole household), or an actual user id for icloud_private,
-- where each connected household member has their own Apple ID and thus
-- their own private library — see app.plugins.photos.indexer and
-- PhotosPlugin._photo_index_user_id. Without this dimension, two users
-- sharing one icloud_private widget clobbered each other's scan results.
CREATE TABLE IF NOT EXISTS photo_index (
    widget_id TEXT NOT NULL,
    user_id TEXT NOT NULL DEFAULT '',
    photo_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    generation INTEGER NOT NULL,
    PRIMARY KEY (widget_id, user_id, photo_id)
);
-- Not indexed here: on an upgrade this CREATE TABLE is a no-op against the
-- pre-existing (pre-`user_id`) table, so an index referencing `user_id`
-- would fail before migration 014 gets a chance to add the column.
-- Migration 014 creates this same index itself, after rebuilding the table.

CREATE TABLE IF NOT EXISTS photo_index_meta (
    widget_id TEXT NOT NULL,
    user_id TEXT NOT NULL DEFAULT '',
    generation INTEGER NOT NULL,
    updated_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ok',
    last_error TEXT,
    PRIMARY KEY (widget_id, user_id)
);

-- Dedup for the severe-weather scheduler job: tracks which NWS alert (or
-- synthesized forecast-heuristic) keys have already been turned into an
-- `alerts` row for a given weather widget, so a 15-minute poll doesn't
-- re-alert on the same ongoing warning. No expiry/cleanup — same
-- unbounded-growth tradeoff as the alerts table itself.
CREATE TABLE IF NOT EXISTS severe_weather_seen (
    widget_id TEXT NOT NULL,
    alert_key TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    PRIMARY KEY (widget_id, alert_key)
);

-- A household member's own RSS feed catalog, independent of any single
-- widget instance — feeds are added/removed here once, then any of that
-- same user's RSS tiles picks a subset via feed_ids in its (personal-scope)
-- widget settings. Deliberately per-user rather than shared across the
-- household: each member reads different headlines (see
-- app.plugins.rss.plugin's settings_scope comment).
CREATE TABLE IF NOT EXISTS rss_feeds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    url TEXT NOT NULL,
    name TEXT,
    item_limit INTEGER NOT NULL DEFAULT 10,
    created_at TEXT NOT NULL,
    UNIQUE (user_id, url)
);
CREATE INDEX IF NOT EXISTS idx_rss_feeds_user_id ON rss_feeds (user_id);

-- Per-user third-party credentials (currently just iCloud) — the user-level
-- analogue of network_integrations above, which holds one shared credential
-- per physical LAN device for the whole household. `credentials` is a JSON
-- blob with any password-shaped value Fernet-encrypted per-key (same
-- mechanism as network_integrations/app_settings, see app.crypto). `provider`
-- lets one user hold more than one kind of credential (e.g. iCloud today,
-- something else later) without a new table per provider.
CREATE TABLE IF NOT EXISTS user_credentials (
    user_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    credentials TEXT NOT NULL,
    PRIMARY KEY (user_id, provider)
);
"""
