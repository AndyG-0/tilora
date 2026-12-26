"""Frozen copy of `app.storage.db._SCHEMA` as it was at user_version 6,
right before migration 007 moved the LAN-device plugins' connection settings
into `network_integrations` (taken from the parent of commit 7140777).

`_SCHEMA` is always the *current* table shapes, so a test that has to prove an
old database still upgrades cleanly through migration 007 builds it from this
instead. Never edit it to track later schema changes: its whole point is to
stay what a v6 database actually looks like on disk.
"""

V6_SCHEMA = """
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

CREATE TABLE IF NOT EXISTS widget_layout (
    user_id TEXT NOT NULL,
    device_id TEXT NOT NULL,
    widget_id TEXT NOT NULL,
    layout TEXT NOT NULL,
    PRIMARY KEY (user_id, device_id, widget_id)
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

CREATE TABLE IF NOT EXISTS custom_widgets (
    id TEXT PRIMARY KEY,
    type TEXT NOT NULL,
    layout TEXT NOT NULL,
    tab TEXT
);

CREATE TABLE IF NOT EXISTS removed_widget_ids (
    widget_id TEXT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS photo_index (
    widget_id TEXT NOT NULL,
    photo_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    generation INTEGER NOT NULL,
    PRIMARY KEY (widget_id, photo_id)
);
CREATE INDEX IF NOT EXISTS idx_photo_index_widget_position ON photo_index (widget_id, position);

CREATE TABLE IF NOT EXISTS photo_index_meta (
    widget_id TEXT PRIMARY KEY,
    generation INTEGER NOT NULL,
    updated_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ok',
    last_error TEXT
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

CREATE TABLE IF NOT EXISTS packages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    widget_id TEXT NOT NULL,
    tracking_number TEXT NOT NULL,
    carrier TEXT,
    label TEXT,
    status TEXT,
    last_event TEXT,
    eta_date TEXT,
    delivered INTEGER NOT NULL DEFAULT 0,
    added_at TEXT NOT NULL,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_packages_widget ON packages (widget_id, delivered, eta_date);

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
"""
