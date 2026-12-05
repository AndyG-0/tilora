from __future__ import annotations

from datetime import date

import httpx
import pytest
import respx

from app.integrations import nasa_open_api_client as nasa
from app.storage.cache import cache

START = date(2026, 12, 5)
END = date(2026, 12, 11)
FEED_URL = "https://api.nasa.gov/neo/rest/v1/feed"


def neo(neo_id: str, lunar: str, *, hazardous: bool = False, epoch_ms: int = 1_796_428_800_000) -> dict:
    return {
        "id": neo_id,
        "name": f" ({neo_id}) ",
        "nasa_jpl_url": f"https://ssd.jpl.nasa.gov/?sstr={neo_id}",
        "is_potentially_hazardous_asteroid": hazardous,
        "estimated_diameter": {"meters": {"estimated_diameter_min": 10.5, "estimated_diameter_max": 23.4}},
        "close_approach_data": [
            {
                "epoch_date_close_approach": epoch_ms,
                "relative_velocity": {"kilometers_per_second": "12.5"},
                "miss_distance": {"lunar": lunar, "kilometers": "384400"},
                "orbiting_body": "Earth",
            }
        ],
    }


FEED = {
    "near_earth_objects": {
        "2026-12-05": [neo("a", "12.0"), neo("b", "0.8", hazardous=True)],
        "2026-12-06": [neo("c", "3.1")],
    }
}


@respx.mock
async def test_neo_feed_is_flattened_nearest_first():
    respx.get(FEED_URL).mock(return_value=httpx.Response(200, json=FEED))

    approaches = await nasa.get_neo_feed("k", START, END)

    assert [a["id"] for a in approaches] == ["b", "c", "a"]
    assert approaches[0] == {
        "id": "b",
        "name": "(b)",
        "close_approach_at": "2026-12-05T00:00:00Z",
        "miss_lunar": 0.8,
        "miss_km": 384400.0,
        "velocity_kps": 12.5,
        "diameter_m_min": 10.5,
        "diameter_m_max": 23.4,
        "hazardous": True,
        "jpl_url": "https://ssd.jpl.nasa.gov/?sstr=b",
    }


@respx.mock
async def test_neo_feed_is_cached():
    route = respx.get(FEED_URL).mock(return_value=httpx.Response(200, json=FEED))

    await nasa.get_neo_feed("k", START, END)
    await nasa.get_neo_feed("k", START, END)

    assert route.call_count == 1


async def test_neo_feed_refuses_windows_over_seven_days():
    with pytest.raises(ValueError):
        await nasa.get_neo_feed("k", START, date(2026, 12, 12))


@respx.mock
async def test_rate_limit_pauses_every_keyed_call():
    feed = respx.get(FEED_URL).mock(return_value=httpx.Response(429, headers={"Retry-After": "120"}))
    donki = respx.get("https://api.nasa.gov/DONKI/FLR").mock(return_value=httpx.Response(200, json=[]))

    with pytest.raises(nasa.NASAApiError) as first:
        await nasa.get_neo_feed("k", START, END)
    with pytest.raises(nasa.NASAApiError) as second:
        await nasa.get_donki("k", "FLR", START, END)

    assert first.value.code == "rate_limited"
    assert first.value.retry_after == 120
    assert second.value.code == "rate_limited"
    assert feed.call_count == 1
    assert donki.call_count == 0


@respx.mock
async def test_errors_never_carry_the_key():
    respx.get(FEED_URL).mock(side_effect=httpx.ConnectError("boom for https://api.nasa.gov/?api_key=secret"))

    with pytest.raises(nasa.NASAApiError) as caught:
        await nasa.get_neo_feed("secret", START, END)

    assert caught.value.code == "unreachable"
    assert "secret" not in str(caught.value)


@respx.mock
async def test_rejected_key_is_an_auth_error():
    respx.get(FEED_URL).mock(return_value=httpx.Response(403))

    with pytest.raises(nasa.NASAApiError) as caught:
        await nasa.get_neo_feed("k", START, END)

    assert caught.value.code == "auth"


@respx.mock
async def test_donki_empty_body_means_no_events():
    respx.get("https://api.nasa.gov/DONKI/GST").mock(return_value=httpx.Response(200, content=b""))

    assert await nasa.get_donki("k", "GST", START, END) == []


@respx.mock
async def test_donki_notifications_ask_for_every_type():
    route = respx.get("https://api.nasa.gov/DONKI/notifications").mock(return_value=httpx.Response(200, json=[]))

    await nasa.get_donki("k", "notifications", START, END)

    assert route.calls.last.request.url.params["type"] == "all"


@respx.mock
async def test_epic_uses_the_keyless_feed_and_builds_archive_urls():
    route = respx.get("https://epic.gsfc.nasa.gov/api/natural").mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    "identifier": "20261203011036",
                    "caption": "This image was taken by NASA's EPIC camera",
                    "image": "epic_1b_20261203011036",
                    "centroid_coordinates": {"lat": -12.5, "lon": 160.25},
                    "date": "2026-12-03 01:10:36",
                },
                {
                    "identifier": "20261203000342",
                    "caption": "",
                    "image": "epic_1b_20261203000342",
                    "centroid_coordinates": {"lat": -12.4, "lon": 177.0},
                    "date": "2026-12-03 00:03:42",
                },
            ],
        )
    )

    latest = await nasa.get_epic_latest("natural")

    assert "api_key" not in str(route.calls.last.request.url)
    assert latest["date"] == "2026-12-03"
    assert [f["identifier"] for f in latest["images"]] == ["20261203000342", "20261203011036"]
    assert latest["images"][0]["image_url"] == (
        "https://epic.gsfc.nasa.gov/archive/natural/2026/12/03/jpg/epic_1b_20261203000342.jpg"
    )
    assert latest["images"][0]["time"] == "2026-12-03T00:03:42Z"
    assert latest["images"][0]["lon"] == 177.0


@respx.mock
async def test_epic_429_does_not_pause_the_keyed_api():
    respx.get("https://epic.gsfc.nasa.gov/api/natural").mock(return_value=httpx.Response(429))

    with pytest.raises(nasa.NASAApiError):
        await nasa.get_epic_latest("natural")

    assert cache.get(nasa.BACKOFF_KEY) is None
