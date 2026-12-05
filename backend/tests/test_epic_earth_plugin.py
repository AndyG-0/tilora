from __future__ import annotations

import httpx
import respx

from app.plugins.epic_earth.plugin import EpicEarthPlugin

EPIC = [
    {
        "identifier": "20261203000342",
        "caption": "EPIC",
        "image": "epic_RGB_20261203000342",
        "centroid_coordinates": {"lat": -12.4, "lon": 177.0},
        "date": "2026-12-03 00:03:42",
    }
]


def make(**settings) -> EpicEarthPlugin:
    return EpicEarthPlugin({"id": "epic_earth", "settings": settings})


@respx.mock
async def test_summary_lists_frames_with_settings():
    respx.get("https://epic.gsfc.nasa.gov/api/enhanced").mock(return_value=httpx.Response(200, json=EPIC))

    summary = await make(collection="enhanced", cycle_seconds=5).get_summary()

    assert summary["collection"] == "enhanced"
    assert summary["cycle_seconds"] == 5
    assert summary["date"] == "2026-12-03"
    assert summary["images"][0]["image_url"].startswith("https://epic.gsfc.nasa.gov/archive/enhanced/2026/12/03/")


@respx.mock
async def test_bad_settings_fall_back_to_safe_values():
    respx.get("https://epic.gsfc.nasa.gov/api/natural").mock(return_value=httpx.Response(200, json=[]))

    summary = await make(collection="infrared", cycle_seconds=0).get_summary()

    assert summary["collection"] == "natural"
    assert summary["cycle_seconds"] == 2
    assert summary["images"] == []


@respx.mock
async def test_upstream_failure_is_a_tile_error():
    respx.get("https://epic.gsfc.nasa.gov/api/natural").mock(return_value=httpx.Response(502))

    summary = await make().get_summary()

    assert summary["error_code"] == "upstream_error"
    assert summary["images"] == []


@respx.mock
async def test_detail_matches_summary():
    respx.get("https://epic.gsfc.nasa.gov/api/natural").mock(return_value=httpx.Response(200, json=EPIC))

    detail = await make().get_detail()

    assert len(detail["images"]) == 1
