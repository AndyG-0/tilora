from __future__ import annotations

import logging
from datetime import datetime

import pytest

import app.plugins.ai_insights.plugin as ai_plugin_module
import app.plugins.speedtest.plugin as speedtest_plugin_module
import app.scheduler as scheduler_module
from app import config
from app.ai.provider import PromptResult
from app.plugins.ai_insights.plugin import AIInsightsPlugin
from app.plugins.base import registry
from app.plugins.clock.plugin import ClockPlugin
from app.plugins.photos.plugin import PhotosPlugin
from app.plugins.speedtest.plugin import SpeedtestPlugin
from app.plugins.weather.plugin import WeatherPlugin
from app.storage import db


@pytest.fixture
def dashboard_yaml(tmp_path, monkeypatch):
    path = tmp_path / "dashboard.yaml"
    path.write_text("widgets: []\n")
    monkeypatch.setattr(config, "DASHBOARD_CONFIG_PATH", path)
    return path


def make_ai_plugin() -> AIInsightsPlugin:
    return AIInsightsPlugin({"id": "ai-insights", "settings": {"cron": "30 6 * * *", "prompt": "Say hello"}})


def make_photos_plugin(**settings) -> PhotosPlugin:
    return PhotosPlugin({"id": "photos", "settings": {"directory": "/tmp/does-not-matter", **settings}})


def make_speedtest_plugin(**settings) -> SpeedtestPlugin:
    return SpeedtestPlugin({"id": "speedtest", "settings": {"title": "Speedtest", "interval_minutes": 60, **settings}})


def make_weather_plugin() -> WeatherPlugin:
    return WeatherPlugin({"id": "weather", "settings": {"latitude": 0, "longitude": 0}})


# --- sync_jobs / unschedule ---------------------------------------------------


def test_sync_all_jobs_registers_each_plugins_jobs_under_stable_ids():
    # These ids are what replace_existing keys off — renaming one would leave
    # an old job running next to the new one after an upgrade.
    registry.register(make_ai_plugin())
    registry.register(make_photos_plugin())
    registry.register(make_speedtest_plugin())
    registry.register(make_weather_plugin())
    registry.register(ClockPlugin({"id": "clock", "settings": {}}))

    scheduler_module.sync_all_jobs()

    job_ids = {job.id for job in scheduler_module.scheduler.get_jobs()}
    assert job_ids == {
        "ai-widget:ai-insights",
        "photo-index:photos",
        "speedtest:speedtest",
        "severe-weather:weather",
    }


def test_sync_all_jobs_skips_plugins_with_unschedulable_settings(caplog):
    bad_ai = AIInsightsPlugin({"id": "bad-ai", "settings": {"cron": "not a cron", "prompt": "Hi"}})
    bad_speedtest = SpeedtestPlugin({"id": "bad-speedtest", "settings": {"interval_minutes": "soon"}})
    bad_photos = PhotosPlugin(
        {"id": "bad-photos", "settings": {"directory": "/tmp/does-not-matter", "index_refresh_seconds": "slow"}}
    )
    registry.register(bad_ai)
    registry.register(bad_speedtest)
    registry.register(bad_photos)
    registry.register(make_weather_plugin())

    with caplog.at_level(logging.ERROR, logger="app.scheduler"):
        scheduler_module.sync_all_jobs()

    job_ids = {job.id for job in scheduler_module.scheduler.get_jobs()}
    assert job_ids == {"severe-weather:weather"}
    messages = "\n".join(record.getMessage() for record in caplog.records)
    assert "bad-ai" in messages
    assert "bad-speedtest" in messages
    assert "bad-photos" in messages


def test_sync_jobs_replaces_an_existing_job():
    plugin = make_speedtest_plugin(interval_minutes=60)
    scheduler_module.sync_jobs(plugin)
    plugin.config["settings"]["interval_minutes"] = 5

    scheduler_module.sync_jobs(plugin)

    jobs = scheduler_module.scheduler.get_jobs()
    assert [job.id for job in jobs] == ["speedtest:speedtest"]
    assert jobs[0].trigger.interval.total_seconds() == 5 * 60


def test_sync_jobs_is_a_noop_for_a_plugin_without_jobs():
    scheduler_module.sync_jobs(ClockPlugin({"id": "clock", "settings": {}}))

    assert scheduler_module.scheduler.get_jobs() == []


def test_unschedule_removes_only_that_plugins_jobs():
    ai = make_ai_plugin()
    photos = make_photos_plugin()
    scheduler_module.sync_jobs(ai)
    scheduler_module.sync_jobs(photos)

    scheduler_module.unschedule(ai)

    assert scheduler_module.scheduler.get_job("ai-widget:ai-insights") is None
    assert scheduler_module.scheduler.get_job("photo-index:photos") is not None


def test_unschedule_still_removes_jobs_when_settings_cannot_build_a_trigger():
    plugin = make_speedtest_plugin()
    scheduler_module.sync_jobs(plugin)
    plugin.config["settings"]["interval_minutes"] = "not a number"

    scheduler_module.unschedule(plugin)  # must not raise

    assert scheduler_module.scheduler.get_job("speedtest:speedtest") is None


def test_unschedule_is_a_noop_for_jobs_never_scheduled():
    scheduler_module.unschedule(make_speedtest_plugin())  # must not raise
    scheduler_module.unschedule(ClockPlugin({"id": "clock", "settings": {}}))  # must not raise


# --- AI Insights --------------------------------------------------------------


def test_ai_job_runs_the_prompt_on_its_cron():
    plugin = make_ai_plugin()

    scheduler_module.sync_jobs(plugin)

    job = scheduler_module.scheduler.get_job("ai-widget:ai-insights")
    assert job.func == plugin.run_now
    assert str(job.trigger.fields[job.trigger.FIELD_NAMES.index("hour")]) == "6"
    assert str(job.trigger.fields[job.trigger.FIELD_NAMES.index("minute")]) == "30"


def test_ai_needs_reschedule_only_for_cron():
    plugin = make_ai_plugin()

    assert plugin.needs_reschedule({"cron"})
    assert not plugin.needs_reschedule({"prompt", "title", "topics", "language"})


def test_ai_validate_settings_rejects_a_bad_cron():
    plugin = make_ai_plugin()

    with pytest.raises(ValueError, match="Invalid cron"):
        plugin.validate_settings({"cron": "61 * * * *"})
    with pytest.raises(ValueError, match="must be a string"):
        plugin.validate_settings({"cron": 5})
    with pytest.raises(ValueError, match="must be a string"):
        plugin.validate_settings({"cron": None})
    plugin.validate_settings({"cron": "*/5 * * * *"})  # must not raise
    plugin.validate_settings({"prompt": "Hi"})  # must not raise


async def test_ai_run_now_records_successful_run(tmp_db, dashboard_yaml, monkeypatch):
    plugin = make_ai_plugin()
    registry.register(plugin)

    async def fake_run_prompt(self, prompt, max_tool_rounds=4, system_prompt=None):
        return PromptResult("Sunny and 75.")

    monkeypatch.setattr("app.ai.provider.AIProvider.run_prompt", fake_run_prompt)

    await plugin.run_now()

    latest = db.latest_ai_run(plugin.id)
    assert latest["text"] == "Sunny and 75."


async def test_ai_run_now_passes_topics_as_allowed_widget_ids(tmp_db, dashboard_yaml, monkeypatch):
    plugin = AIInsightsPlugin(
        {
            "id": "ai-insights",
            "settings": {"cron": "30 6 * * *", "prompt": "Say hello", "topics": ["calendar", "weather"]},
        }
    )
    registry.register(plugin)
    captured = {}

    async def fake_ask(text, system_prompt=None, user=None, allowed_widget_ids=None):
        captured["allowed_widget_ids"] = allowed_widget_ids
        return PromptResult("Sunny and 75.")

    monkeypatch.setattr(ai_plugin_module.assistant, "ask", fake_ask)

    await plugin.run_now()

    assert captured["allowed_widget_ids"] == ["calendar", "weather"]


async def test_ai_run_now_passes_none_when_no_topics_selected(tmp_db, dashboard_yaml, monkeypatch):
    plugin = make_ai_plugin()
    registry.register(plugin)
    captured = {}

    async def fake_ask(text, system_prompt=None, user=None, allowed_widget_ids=None):
        captured["allowed_widget_ids"] = allowed_widget_ids
        return PromptResult("Sunny and 75.")

    monkeypatch.setattr(ai_plugin_module.assistant, "ask", fake_ask)

    await plugin.run_now()

    assert captured["allowed_widget_ids"] is None


async def test_ai_run_now_passes_no_system_prompt_for_default_language(tmp_db, dashboard_yaml, monkeypatch):
    plugin = make_ai_plugin()
    registry.register(plugin)
    captured = {}

    async def fake_ask(text, system_prompt=None, user=None, allowed_widget_ids=None):
        captured["system_prompt"] = system_prompt
        return PromptResult("Sunny and 75.")

    monkeypatch.setattr(ai_plugin_module.assistant, "ask", fake_ask)

    await plugin.run_now()

    assert captured["system_prompt"] is None


async def test_ai_run_now_passes_locale_instruction_for_configured_language(tmp_db, dashboard_yaml, monkeypatch):
    plugin = AIInsightsPlugin(
        {
            "id": "ai-insights",
            "settings": {"cron": "30 6 * * *", "prompt": "Say hello", "language": "es"},
        }
    )
    registry.register(plugin)
    captured = {}

    async def fake_ask(text, system_prompt=None, user=None, allowed_widget_ids=None):
        captured["system_prompt"] = system_prompt
        return PromptResult("Sunny and 75.")

    monkeypatch.setattr(ai_plugin_module.assistant, "ask", fake_ask)

    await plugin.run_now()

    assert captured["system_prompt"] == "Respond in Spanish."


async def test_ai_run_now_swallows_exceptions(tmp_db, monkeypatch):
    plugin = make_ai_plugin()
    registry.register(plugin)

    async def failing_run_prompt(self, prompt, max_tool_rounds=4):
        raise RuntimeError("provider exploded")

    monkeypatch.setattr("app.ai.provider.AIProvider.run_prompt", failing_run_prompt)

    await plugin.run_now()  # must not raise

    assert db.latest_ai_run(plugin.id) is None


async def test_ai_run_now_resolves_owner_or_admin_user(tmp_db, dashboard_yaml, monkeypatch):
    db.create_user("test-user", "Test User", None, None, None, None, "2026-01-01T00:00:00Z", role="admin")
    plugin = make_ai_plugin()
    registry.register(plugin)
    captured = {}

    async def fake_ask(text, system_prompt=None, user=None, allowed_widget_ids=None):
        captured["user"] = user
        return PromptResult("Sunny and 75.")

    monkeypatch.setattr(ai_plugin_module.assistant, "ask", fake_ask)

    # Base dashboard widget resolves admin user
    await plugin.run_now()
    assert captured["user"]["id"] == "test-user"

    # Custom widget with owner resolves owner user
    db.create_user("alice", "Alice", None, None, None, None, "2026-01-01T00:00:00Z", role="member")
    db.save_custom_widget(
        "ai-custom",
        "ai_insights",
        {"colSpan": 1, "rowSpan": 1},
        "home",
        owner_user_id="alice",
    )
    custom_plugin = AIInsightsPlugin({"id": "ai-custom", "settings": {"cron": "* * * * *", "prompt": "Hi"}})
    registry.register(custom_plugin)

    await custom_plugin.run_now()
    assert captured["user"]["id"] == "alice"


# --- Photos -------------------------------------------------------------------


def test_photo_index_job_runs_immediately():
    plugin = make_photos_plugin()

    scheduler_module.sync_jobs(plugin)

    job = scheduler_module.scheduler.get_job("photo-index:photos")
    assert job.func == plugin.index
    now = datetime.now(job.next_run_time.tzinfo)
    assert abs((job.next_run_time - now).total_seconds()) < 5


def test_photo_index_job_uses_index_refresh_seconds():
    plugin = make_photos_plugin(index_refresh_seconds=7200)

    scheduler_module.sync_jobs(plugin)

    job = scheduler_module.scheduler.get_job("photo-index:photos")
    assert job.trigger.interval.total_seconds() == 7200


def test_photos_needs_reschedule_only_for_source_relevant_settings():
    plugin = make_photos_plugin()

    assert plugin.needs_reschedule({"directory"})
    assert plugin.needs_reschedule({"interval_seconds", "provider"})
    assert not plugin.needs_reschedule({"interval_seconds", "index_refresh_seconds"})


# --- Speedtest ----------------------------------------------------------------


def test_speedtest_job_uses_interval_minutes_setting():
    plugin = make_speedtest_plugin(interval_minutes=15)

    scheduler_module.sync_jobs(plugin)

    job = scheduler_module.scheduler.get_job("speedtest:speedtest")
    assert job.func == plugin.run_now
    assert job.trigger.interval.total_seconds() == 15 * 60


def test_speedtest_needs_reschedule_only_for_interval_minutes():
    plugin = make_speedtest_plugin()

    assert plugin.needs_reschedule({"interval_minutes"})
    assert not plugin.needs_reschedule({"title"})


async def test_speedtest_run_now_records_successful_run(tmp_db, monkeypatch):
    plugin = make_speedtest_plugin()

    def fake_run_speedtest():
        return {"download_mbps": 300.0, "upload_mbps": 30.0, "ping_ms": 5.0, "server_name": "Fast ISP"}

    monkeypatch.setattr(speedtest_plugin_module.speedtest_runner, "run_speedtest", fake_run_speedtest)

    await plugin.run_now()

    latest = db.latest_speedtest_run(plugin.id)
    assert latest["server_name"] == "Fast ISP"
    assert latest["download_mbps"] == 300.0


async def test_speedtest_run_now_swallows_exceptions(tmp_db, monkeypatch):
    plugin = make_speedtest_plugin()

    def failing_run_speedtest():
        raise RuntimeError("network unreachable")

    monkeypatch.setattr(speedtest_plugin_module.speedtest_runner, "run_speedtest", failing_run_speedtest)

    await plugin.run_now()  # must not raise

    assert db.latest_speedtest_run(plugin.id) is None


# --- plugins without background work ------------------------------------------


def test_plugin_hooks_default_to_no_background_work():
    plugin = ClockPlugin({"id": "clock", "settings": {}})

    assert plugin.jobs() == []
    assert not plugin.needs_reschedule({"anything"})
    assert not plugin.supports_run_now
