from __future__ import annotations

import pytest

from app import config


@pytest.fixture
def dashboard_yaml(tmp_path, monkeypatch):
    path = tmp_path / "dashboard.yaml"
    path.write_text(
        """
widgets:
  - id: weather
    type: weather
    enabled: true
    layout: { col: 1, row: 1, colSpan: 1, rowSpan: 1 }
    settings: { latitude: 1, longitude: 2 }
  - id: disabled-widget
    type: weather
    enabled: false
    layout: { col: 2, row: 1, colSpan: 1, rowSpan: 1 }
    settings: {}
"""
    )
    monkeypatch.setattr(config, "DASHBOARD_CONFIG_PATH", path)
    return path


def test_load_dashboard_config_parses_widgets(dashboard_yaml):
    parsed = config.load_dashboard_config()
    ids = [w["id"] for w in parsed["widgets"]]
    assert ids == ["weather", "disabled-widget"]


def test_widget_config_returns_matching_widget(dashboard_yaml):
    widget = config.widget_config("weather")
    assert widget["type"] == "weather"
    assert widget["settings"] == {"latitude": 1, "longitude": 2}


def test_widget_config_raises_for_unknown_id(dashboard_yaml):
    with pytest.raises(KeyError):
        config.widget_config("nonexistent")


async def test_effective_settings_falls_back_to_env_defaults(tmp_db):
    result = await config.effective_settings()
    assert result["timezone"] == config.settings.timezone
    assert result["ai_model"] == config.settings.ai_model


async def test_effective_settings_layers_db_overrides_on_top(tmp_db, monkeypatch):
    from app.storage import db

    db.save_app_settings({"timezone": "America/Chicago"})

    result = await config.effective_settings()
    assert result["timezone"] == "America/Chicago"
    assert result["ai_model"] == config.settings.ai_model


async def test_effective_settings_does_not_block_the_event_loop(tmp_db, monkeypatch):
    import threading

    from app.storage import db

    recorded_thread: threading.Thread | None = None
    real_get_app_settings = db.get_app_settings

    def spy():
        nonlocal recorded_thread
        recorded_thread = threading.current_thread()
        return real_get_app_settings()

    monkeypatch.setattr(db, "get_app_settings", spy)

    await config.effective_settings()

    assert recorded_thread is not None
    assert recorded_thread is not threading.main_thread()


def test_resolve_tabs_defaults_when_unconfigured():
    assert config.resolve_tabs({"widgets": []}) == [{"id": "default", "name": "Dashboard"}]


def test_resolve_tabs_returns_configured_tabs():
    tabs = [{"id": "home", "name": "Home"}, {"id": "media", "name": "Media"}]
    assert config.resolve_tabs({"tabs": tabs, "widgets": []}) == tabs


def test_list_widget_configs_returns_yaml_widgets_unchanged(dashboard_yaml, tmp_db):
    parsed = config.load_dashboard_config()

    widgets = config.list_widget_configs(parsed)

    ids = [w["id"] for w in widgets]
    assert ids == ["weather", "disabled-widget"]


def test_list_widget_configs_appends_custom_widgets(dashboard_yaml, tmp_db):
    from app.storage import db

    db.save_custom_widget("weather-abc123", "weather", {"col": 2, "row": 2, "colSpan": 1, "rowSpan": 1}, "media")
    parsed = config.load_dashboard_config()

    widgets = config.list_widget_configs(parsed)

    custom = next(w for w in widgets if w["id"] == "weather-abc123")
    assert custom == {
        "id": "weather-abc123",
        "type": "weather",
        "enabled": True,
        "layout": {"col": 2, "row": 2, "colSpan": 1, "rowSpan": 1},
        "settings": {},
        "tab": "media",
        "owner_user_id": None,
    }


def test_list_widget_configs_omits_tab_key_when_unset(dashboard_yaml, tmp_db):
    from app.storage import db

    db.save_custom_widget("weather-abc123", "weather", {"col": 2, "row": 2, "colSpan": 1, "rowSpan": 1}, None)
    parsed = config.load_dashboard_config()

    widgets = config.list_widget_configs(parsed)

    custom = next(w for w in widgets if w["id"] == "weather-abc123")
    assert "tab" not in custom


def _insert_legacy_removed_widget_id(db, widget_id):
    # removed_widget_ids is a legacy table with no writer left in app code;
    # seed a row directly so these tests can prove it doesn't filter anything.
    with db._connect() as conn:
        conn.execute("INSERT INTO removed_widget_ids (widget_id) VALUES (?)", (widget_id,))


def test_list_widget_configs_still_includes_removed_yaml_widget(dashboard_yaml, tmp_db):
    # Existence vs. visibility split: list_widget_configs answers "does this
    # widget exist" (used to construct every Plugin instance at startup) and
    # must never filter by hidden/removed state — that's a per-(user,
    # device) concern handled only by app.api.widgets's visibility filter.
    from app.storage import db

    _insert_legacy_removed_widget_id(db, "weather")
    parsed = config.load_dashboard_config()

    widgets = config.list_widget_configs(parsed)

    assert "weather" in [w["id"] for w in widgets]


def test_list_widget_configs_still_includes_removed_custom_widget(dashboard_yaml, tmp_db):
    from app.storage import db

    db.save_custom_widget("weather-abc123", "weather", {"col": 2, "row": 2, "colSpan": 1, "rowSpan": 1}, None)
    _insert_legacy_removed_widget_id(db, "weather-abc123")
    parsed = config.load_dashboard_config()

    widgets = config.list_widget_configs(parsed)

    assert "weather-abc123" in [w["id"] for w in widgets]


def test_cors_origins_splits_comma_separated_list():
    cfg = config.Settings(cors_origin="http://localhost:5173, http://192.168.1.50:3000 ,  ")
    assert cfg.cors_origins == ["http://localhost:5173", "http://192.168.1.50:3000"]


def test_cors_origin_regex_matches_lan_origins():
    import re

    regex = re.compile(config.settings.cors_origin_regex)
    # Localhost and loopback
    assert regex.fullmatch("http://localhost:5173")
    assert regex.fullmatch("http://127.0.0.1:8000")
    assert regex.fullmatch("http://0.0.0.0:5173")
    # Private RFC 1918 networks
    assert regex.fullmatch("http://192.168.1.50:5173")
    assert regex.fullmatch("http://192.168.0.1:3000")
    assert regex.fullmatch("http://10.0.0.15:5173")
    assert regex.fullmatch("http://172.20.10.5:5173")
    # mDNS local domains
    assert regex.fullmatch("http://andys-macbook.local:5173")
    assert regex.fullmatch("https://tilora.local")
    # Disallow non-LAN public origins
    assert not regex.fullmatch("http://malicious.example.com")
    assert not regex.fullmatch("http://8.8.8.8:5173")
