from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest
import respx

from app import config
from app.integrations import nasa_client
from app.plugins.nasa_apod.plugin import NASAApodPlugin
from app.storage import db

HD = "https://assets.science.nasa.gov/dynamicimage/assets/science/cds/apod/apod/2026/august/nebula.jpg"
SIZED = f"{HD}?w=1600&fit=clip"
VIDEO_STILL = "https://assets.science.nasa.gov/dynamicimage/assets/science/cds/apod/apod/2026/august/still.jpg"
PAGE = "https://science.nasa.gov/image-article/apod-2026-august-5-a-beautiful-nebula/"

# Entries as NASA's apod-basic feed sends them...
IMAGE_ENTRY = {
    "title": "A Beautiful Nebula",
    "explanation": "<strong>Explanation:</strong> Some nebula.",
    "permalink": PAGE,
    "url": PAGE,
    "hdurl": HD,
    "media_type": "image",
    "date": "2026-08-05",
    "copyright": "Jane Astronomer",
}

VIDEO_ENTRY = {
    "title": "A Cool Video",
    "explanation": "<strong>Explanation:</strong> Some video.",
    "permalink": "https://science.nasa.gov/image-article/apod-2026-august-6-a-cool-video/",
    "hdurl": VIDEO_STILL,
    "media_type": "video",
    "date": "2026-08-06",
}

# ...and an image day as nasa_client hands it to the plugin (and the DB stores it).
IMAGE_RESPONSE = {
    "title": "A Beautiful Nebula",
    "explanation": "Some nebula.",
    "url": SIZED,
    "hdurl": HD,
    "thumbnail_url": SIZED,
    "page_url": PAGE,
    "media_type": "image",
    "date": "2026-08-05",
    "copyright": "Jane Astronomer",
    "alt": None,
}

FEED = nasa_client.FEED_URL


@pytest.fixture(autouse=True)
def _no_picture_downloads(monkeypatch):
    """Picture caching is tested on its own below; elsewhere a download
    behaves like an unreachable host, which leaves the NASA link in place."""

    async def unreachable(url: str):
        raise nasa_client.NASAError("offline in tests", "unreachable")

    monkeypatch.setattr(nasa_client, "fetch_image", unreachable)


def make_plugin(widget_id: str = "nasa_apod", **settings) -> NASAApodPlugin:
    return NASAApodPlugin({"id": widget_id, "settings": settings})


@respx.mock
async def test_get_summary_returns_the_image_url_for_an_image_day(monkeypatch, tmp_db):
    respx.get(FEED).mock(return_value=httpx.Response(200, json=[IMAGE_ENTRY]))
    plugin = make_plugin()

    summary = await plugin.get_summary()

    assert summary["available"] is True
    assert summary["apod_title"] == "A Beautiful Nebula"
    assert summary["media_type"] == "image"
    assert summary["thumbnail_url"] == SIZED
    assert summary["stale"] is False


@respx.mock
async def test_get_summary_returns_the_thumbnail_url_for_a_video_day(monkeypatch, tmp_db):
    respx.get(FEED).mock(return_value=httpx.Response(200, json=[VIDEO_ENTRY]))
    plugin = make_plugin()

    summary = await plugin.get_summary()

    assert summary["media_type"] == "video"
    assert summary["thumbnail_url"] == f"{VIDEO_STILL}?w=1600&fit=clip"


@respx.mock
async def test_get_summary_uses_the_custom_title(monkeypatch, tmp_db):
    respx.get(FEED).mock(return_value=httpx.Response(200, json=[IMAGE_ENTRY]))
    plugin = make_plugin(title="Space Pic")

    summary = await plugin.get_summary()

    assert summary["title"] == "Space Pic"


@respx.mock
async def test_get_summary_degrades_gracefully_on_api_error(monkeypatch, tmp_db):
    monkeypatch.setattr(nasa_client, "_RETRY_BACKOFF_SECONDS", 0)
    respx.get(FEED).mock(return_value=httpx.Response(500))
    plugin = make_plugin()

    summary = await plugin.get_summary()

    assert summary["available"] is False
    assert summary["error_code"] == "upstream_error"


@respx.mock
async def test_get_summary_persists_on_successful_fetch(monkeypatch, tmp_db):
    respx.get(FEED).mock(return_value=httpx.Response(200, json=[IMAGE_ENTRY]))
    plugin = make_plugin()

    await plugin.get_summary()

    persisted = db.latest_nasa_apod_fetch(plugin.id)
    assert persisted is not None
    assert persisted["title"] == "A Beautiful Nebula"


@respx.mock
async def test_get_summary_falls_back_to_last_good_fetch_on_failure(monkeypatch, tmp_db):
    monkeypatch.setattr(nasa_client, "_RETRY_BACKOFF_SECONDS", 0)
    db.record_nasa_apod_fetch("nasa_apod", IMAGE_RESPONSE)
    respx.get(FEED).mock(return_value=httpx.Response(500))
    plugin = make_plugin()

    summary = await plugin.get_summary()

    assert summary["available"] is True
    assert summary["stale"] is True
    assert summary["apod_title"] == "A Beautiful Nebula"
    assert "fetched_at" in summary


@respx.mock
async def test_get_detail_includes_the_full_explanation_and_copyright(monkeypatch, tmp_db):
    respx.get(FEED).mock(return_value=httpx.Response(200, json=[IMAGE_ENTRY]))
    plugin = make_plugin()

    detail = await plugin.get_detail()

    assert detail["available"] is True
    assert detail["title"] == "NASA Astronomy Picture of the Day"
    assert detail["apod_title"] == "A Beautiful Nebula"
    assert detail["explanation"] == "Some nebula."
    assert detail["hdurl"] == HD
    assert detail["copyright"] == "Jane Astronomer"
    assert detail["stale"] is False


@respx.mock
async def test_get_detail_degrades_gracefully_on_api_error(monkeypatch, tmp_db):
    monkeypatch.setattr(nasa_client, "_RETRY_BACKOFF_SECONDS", 0)
    respx.get(FEED).mock(return_value=httpx.Response(500))
    plugin = make_plugin()

    detail = await plugin.get_detail()

    assert detail["available"] is False
    assert detail["error"].startswith("NASA's picture service is unavailable")


@respx.mock
async def test_get_detail_falls_back_to_last_good_fetch_on_failure(monkeypatch, tmp_db):
    monkeypatch.setattr(nasa_client, "_RETRY_BACKOFF_SECONDS", 0)
    db.record_nasa_apod_fetch("nasa_apod", IMAGE_RESPONSE)
    respx.get(FEED).mock(return_value=httpx.Response(500))
    plugin = make_plugin()

    detail = await plugin.get_detail()

    assert detail["available"] is True
    assert detail["stale"] is True
    assert detail["explanation"] == "Some nebula."
    assert detail["hdurl"] == HD
    assert "fetched_at" in detail


@respx.mock
async def test_get_summary_does_not_refetch_when_todays_picture_is_already_persisted(monkeypatch, tmp_db):
    todays_response = {**IMAGE_ENTRY, "date": datetime.now(UTC).date().isoformat()}
    route = respx.get(FEED).mock(return_value=httpx.Response(200, json=[todays_response]))
    plugin = make_plugin()

    first = await plugin.get_summary()
    second = await plugin.get_detail()

    assert route.call_count == 1
    assert first["apod_title"] == "A Beautiful Nebula"
    assert second["stale"] is False


@respx.mock
async def test_get_summary_refetches_when_persisted_picture_is_from_a_prior_day(monkeypatch, tmp_db):
    db.record_nasa_apod_fetch("nasa_apod", {**IMAGE_RESPONSE, "date": "2020-01-01"})
    todays_response = {**VIDEO_ENTRY, "date": datetime.now(UTC).date().isoformat()}
    route = respx.get(FEED).mock(return_value=httpx.Response(200, json=[todays_response]))
    plugin = make_plugin()

    summary = await plugin.get_summary()

    assert route.call_count == 1
    assert summary["apod_title"] == "A Cool Video"


@respx.mock
async def test_a_429_is_not_retried_until_retry_after_has_passed(monkeypatch, tmp_db):
    db.record_nasa_apod_fetch("nasa_apod", IMAGE_RESPONSE)
    route = respx.get(FEED).mock(
        return_value=httpx.Response(429, headers={"Retry-After": "7200"}, json={"error": {"code": "OVER_RATE_LIMIT"}})
    )
    plugin = make_plugin()

    first = await plugin.get_summary()
    second = await plugin.get_detail()

    assert route.call_count == 1
    assert first["stale"] is True
    assert first["error_code"] == "rate_limited"
    assert "rate limiting" in first["error"]
    assert "2 h" in first["error"]
    assert second["error_code"] == "rate_limited"


@respx.mock
async def test_the_picture_is_cached_and_served_from_our_copy(monkeypatch, tmp_db):
    respx.get(FEED).mock(return_value=httpx.Response(200, json=[IMAGE_ENTRY]))
    downloads = []

    async def fake_fetch_image(url: str):
        downloads.append(url)
        return b"jpeg-bytes", "image/jpeg"

    monkeypatch.setattr(nasa_client, "fetch_image", fake_fetch_image)
    plugin = make_plugin()

    first = await plugin.get_summary()
    second = await plugin.get_summary()

    assert downloads == [IMAGE_RESPONSE["url"]]
    assert first["cached_image"] is not None
    assert first["cached_image"].startswith("2026-08-05-") and first["cached_image"].endswith(".jpg")
    assert second["cached_image"] == first["cached_image"]
    assert (config.NASA_APOD_IMAGE_DIR / first["cached_image"]).read_bytes() == b"jpeg-bytes"


@respx.mock
async def test_a_last_good_picture_whose_link_moved_drops_the_dead_link(monkeypatch, tmp_db):
    db.record_nasa_apod_fetch("nasa_apod", IMAGE_RESPONSE)
    respx.get(FEED).mock(return_value=httpx.Response(500))

    async def html_page(url: str):
        raise nasa_client.NASAError("no longer serves an image")

    monkeypatch.setattr(nasa_client, "fetch_image", html_page)
    plugin = make_plugin()

    summary = await plugin.get_summary()

    assert summary["available"] is True
    assert summary["cached_image"] is None
    assert summary["thumbnail_url"] is None


def test_image_route_serves_cached_pictures_and_rejects_other_names():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api import nasa_apod as nasa_apod_api
    from app.auth import get_current_user

    app = FastAPI()
    app.include_router(nasa_apod_api.router)
    app.dependency_overrides[get_current_user] = lambda: {"id": "member", "role": "member"}
    client = TestClient(app)
    config.NASA_APOD_IMAGE_DIR.mkdir(parents=True)
    (config.NASA_APOD_IMAGE_DIR / "2026-08-05-0123456789ab.jpg").write_bytes(b"jpeg-bytes")

    ok = client.get("/api/nasa_apod/images/2026-08-05-0123456789ab.jpg")
    bad_name = client.get("/api/nasa_apod/images/secret.key")
    missing = client.get("/api/nasa_apod/images/2026-08-06-0123456789ab.jpg")

    assert ok.status_code == 200
    assert ok.content == b"jpeg-bytes"
    assert ok.headers["content-type"] == "image/jpeg"
    assert bad_name.status_code == 404
    assert missing.status_code == 404
