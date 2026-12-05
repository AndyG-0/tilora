from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest
import respx

from app.plugins.space_watch import plugin as space_watch
from app.plugins.space_watch.plugin import SpaceWatchPlugin, g_scale, summarize_space_weather

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
FEED_URL = "https://api.nasa.gov/neo/rest/v1/feed"
DONKI = "https://api.nasa.gov/DONKI"


def neo(neo_id: str, lunar: str, at: datetime, *, hazardous: bool = False) -> dict:
    return {
        "id": neo_id,
        "name": neo_id,
        "is_potentially_hazardous_asteroid": hazardous,
        "estimated_diameter": {"meters": {"estimated_diameter_min": 20, "estimated_diameter_max": 45}},
        "close_approach_data": [
            {
                "epoch_date_close_approach": int(at.timestamp() * 1000),
                "relative_velocity": {"kilometers_per_second": "9.1"},
                "miss_distance": {"lunar": lunar, "kilometers": "1"},
                "orbiting_body": "Earth",
            }
        ],
    }


FEED = {
    "near_earth_objects": {
        "2026-12-05": [
            # Passed this morning, before NOW: dropped.
            neo("passed", "0.5", datetime(2026, 12, 5, 3, tzinfo=UTC)),
            neo("soon", "4.2", datetime(2026, 12, 5, 18, tzinfo=UTC), hazardous=True),
        ],
        "2026-12-07": [neo("later", "1.7", datetime(2026, 12, 7, 6, tzinfo=UTC))],
    }
}

FLARES = [
    {"classType": "C3.2", "beginTime": "2026-12-01T10:00Z", "peakTime": "2026-12-01T10:12Z"},
    {"classType": "M1.4", "beginTime": "2026-12-03T08:00Z", "peakTime": "2026-12-03T08:20Z"},
    {"classType": "C9.9", "beginTime": "2026-12-04T22:00Z", "peakTime": "2026-12-04T22:05Z"},
]
CMES = [{"startTime": "2026-12-02T04:00Z", "cmeAnalyses": [{"speed": 650, "isMostAccurate": True}]}]
STORMS = [{"startTime": "2026-12-03T00:00Z", "allKpIndex": [{"kpIndex": 5.33}, {"kpIndex": 6.0}]}]


@pytest.fixture
def plugin(monkeypatch):
    monkeypatch.setattr(SpaceWatchPlugin, "_today", staticmethod(lambda: NOW))

    async def settings():
        return {"nasa_api_key": "k"}

    monkeypatch.setattr(space_watch, "effective_settings", settings)
    return SpaceWatchPlugin({"id": "space_watch", "settings": {"title": "Space"}})


def mock_donki(flares=FLARES, cmes=CMES, storms=STORMS):
    respx.get(f"{DONKI}/FLR").mock(return_value=httpx.Response(200, json=flares))
    respx.get(f"{DONKI}/CME").mock(return_value=httpx.Response(200, json=cmes))
    respx.get(f"{DONKI}/GST").mock(return_value=httpx.Response(200, json=storms))


async def test_without_a_key_it_asks_for_one(monkeypatch):
    async def settings():
        return {}

    monkeypatch.setattr(space_watch, "effective_settings", settings)

    summary = await SpaceWatchPlugin({"id": "space_watch", "settings": {}}).get_summary()

    assert summary["configured"] is False
    assert summary["error_code"] == "misconfigured"


@respx.mock
async def test_summary_lists_upcoming_asteroids_nearest_first(plugin):
    feed = respx.get(FEED_URL).mock(return_value=httpx.Response(200, json=FEED))
    mock_donki()

    summary = await plugin.get_summary()

    assert [a["id"] for a in summary["asteroids"]] == ["later", "soon"]
    assert summary["asteroid_count"] == 2
    assert summary["hazardous_count"] == 1
    params = feed.calls.last.request.url.params
    assert (params["start_date"], params["end_date"]) == ("2026-12-05", "2026-12-11")
    assert "error" not in summary


@respx.mock
async def test_summary_reports_space_weather(plugin):
    respx.get(FEED_URL).mock(return_value=httpx.Response(200, json=FEED))
    mock_donki()

    weather = (await plugin.get_summary())["space_weather"]

    assert weather["flare_count"] == 3
    assert weather["latest_flare"]["class_type"] == "C9.9"
    assert weather["strongest_flare"]["class_type"] == "M1.4"
    assert weather["cme_count"] == 1
    assert weather["max_kp"] == 6.0
    assert weather["g_scale"] == "G2"
    assert weather["quiet"] is False


@respx.mock
async def test_asteroids_still_show_when_space_weather_fails(plugin):
    respx.get(FEED_URL).mock(return_value=httpx.Response(200, json=FEED))
    respx.get(f"{DONKI}/FLR").mock(return_value=httpx.Response(503))
    respx.get(f"{DONKI}/CME").mock(return_value=httpx.Response(200, json=[]))
    respx.get(f"{DONKI}/GST").mock(return_value=httpx.Response(200, json=[]))

    summary = await plugin.get_summary()

    assert len(summary["asteroids"]) == 2
    assert summary["space_weather"] is None
    assert "503" in summary["space_weather_error"]
    assert "error" not in summary


@respx.mock
async def test_space_weather_still_shows_when_asteroids_fail(plugin):
    respx.get(FEED_URL).mock(return_value=httpx.Response(500))
    mock_donki()

    summary = await plugin.get_summary()

    assert summary["asteroids"] == []
    assert summary["space_weather"]["cme_count"] == 1
    assert summary["asteroids_error"]
    assert "error" not in summary


@respx.mock
async def test_both_failing_is_a_tile_error(plugin):
    respx.get(FEED_URL).mock(return_value=httpx.Response(403))
    respx.get(f"{DONKI}/FLR").mock(return_value=httpx.Response(403))
    respx.get(f"{DONKI}/CME").mock(return_value=httpx.Response(403))
    respx.get(f"{DONKI}/GST").mock(return_value=httpx.Response(403))

    summary = await plugin.get_summary()

    assert summary["error_code"] == "auth"


@respx.mock
async def test_detail_has_full_lists_and_notifications(plugin):
    respx.get(FEED_URL).mock(return_value=httpx.Response(200, json=FEED))
    mock_donki()
    respx.get(f"{DONKI}/notifications").mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    "messageType": "FLR",
                    "messageIssueTime": "2026-12-03T09:00Z",
                    "messageURL": "https://kauai.ccmc.gsfc.nasa.gov/DONKI/view/Alert/1/1",
                    "messageBody": "## NASA Notice\n## Summary:\nM1.4 flare from AR 4000.\n\n## Notes:\nmore",
                }
            ],
        )
    )

    detail = await plugin.get_detail()

    assert [f["class_type"] for f in detail["flares"]] == ["C9.9", "M1.4", "C3.2"]
    assert detail["cmes"][0]["speed_kps"] == 650
    assert detail["storms"][0]["g_scale"] == "G2"
    assert detail["notifications"][0]["type"] == "FLR"
    assert detail["notifications"][0]["summary"] == "M1.4 flare from AR 4000."


def test_quiet_week_and_g_scale():
    assert g_scale(4.67) is None
    assert g_scale(5.0) == "G1"
    assert g_scale(9.0) == "G5"
    weather = summarize_space_weather([{"class_type": "C2.0"}], [], [])
    assert weather["quiet"] is True


def test_ai_tool_is_exposed(plugin):
    (tool,) = plugin.get_ai_tools()

    assert tool.name == "get_space_watch_space_watch"
