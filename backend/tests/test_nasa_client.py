from __future__ import annotations

import httpx
import pytest
import respx

from app.integrations import nasa_client

FEED = nasa_client.FEED_URL
HD = "https://assets.science.nasa.gov/dynamicimage/assets/science/cds/apod/apod/2026/december/map.jpg"

# Shaped like a real apod-basic entry (2026-12-05), trimmed.
IMAGE_ENTRY = {
    "date": "2026-12-05",
    "post_id": 1531697,
    "title": "MESSENGER&#8217;s First Day",
    "permalink": "https://science.nasa.gov/image-article/apod-2011-october-8-messengers-first-day-2/",
    "media_type": "image",
    "explanation": (
        "<strong>Explanation:</strong> One solar day on a planet is the length of time from "
        '<a href="https://example.com">noon to noon</a>.<br><br>'
        "<strong>Tomorrow's picture: </strong>Sunday's Childe"
    ),
    "credit": '<a href="http://www.nasa.gov/">NASA</a>/<a href="http://www.jhuapl.edu/">JHU APL</a>',
    "copyright": '<a href="http://www.nasa.gov/">NASA</a>/<a href="http://www.jhuapl.edu/">JHU APL</a>',
    "alt": "Two maps of a hemisphere of Mercury.",
    "url": "https://science.nasa.gov/image-article/apod-2011-october-8-messengers-first-day-2/",
    "hdurl": f"{HD}?w=1619&h=992&fit=clip",
}

VIDEO_ENTRY = {
    **IMAGE_ENTRY,
    "date": "2026-11-25",
    "title": "SPHEREx Seeing Through Dust",
    "media_type": "video",
    "permalink": "https://science.nasa.gov/image-article/apod-2026-november-25-spherex-seeing-through-dust/",
    "copyright": "Credit: NASA/JPL-Caltech SPHEREx",
}


@respx.mock
async def test_get_apod_reads_the_newest_entry_as_plain_text():
    route = respx.get(FEED).mock(return_value=httpx.Response(200, json=[IMAGE_ENTRY]))

    result = await nasa_client.get_apod()

    assert route.calls.last.request.url.params["per_page"] == "1"
    assert "api_key" not in route.calls.last.request.url.params
    assert result == {
        "title": "MESSENGER’s First Day",
        "explanation": "One solar day on a planet is the length of time from noon to noon.",
        "url": f"{HD}?w=1600&fit=clip",
        "hdurl": f"{HD}?w=1619&h=992&fit=clip",
        "thumbnail_url": f"{HD}?w=1600&fit=clip",
        "page_url": IMAGE_ENTRY["permalink"],
        "media_type": "image",
        "date": "2026-12-05",
        "copyright": "NASA/JHU APL",
        "alt": "Two maps of a hemisphere of Mercury.",
    }


@respx.mock
async def test_get_apod_video_day_keeps_a_still_and_the_page_that_plays_it():
    respx.get(FEED).mock(return_value=httpx.Response(200, json=[VIDEO_ENTRY]))

    result = await nasa_client.get_apod()

    assert result["media_type"] == "video"
    assert result["thumbnail_url"] == f"{HD}?w=1600&fit=clip"
    assert result["page_url"] == VIDEO_ENTRY["permalink"]
    assert result["copyright"] == "NASA/JPL-Caltech SPHEREx"


@respx.mock
async def test_get_apod_asks_for_a_single_day_by_yymmdd():
    route = respx.get(f"{FEED}/260805").mock(
        return_value=httpx.Response(200, json={**IMAGE_ENTRY, "date": "2026-08-05"})
    )

    result = await nasa_client.get_apod("2026-08-05")

    assert route.called
    assert result["date"] == "2026-08-05"


@respx.mock
async def test_get_apod_raises_on_an_empty_feed():
    respx.get(FEED).mock(return_value=httpx.Response(200, json=[]))

    with pytest.raises(nasa_client.NASAError, match="no picture"):
        await nasa_client.get_apod()


@respx.mock
async def test_get_apod_raises_on_non_json():
    respx.get(FEED).mock(return_value=httpx.Response(200, text="<html></html>"))

    with pytest.raises(nasa_client.NASAError, match="non-JSON"):
        await nasa_client.get_apod()


@respx.mock
async def test_get_apod_raises_on_network_error(monkeypatch):
    monkeypatch.setattr(nasa_client, "_RETRY_BACKOFF_SECONDS", 0)
    respx.get(FEED).mock(side_effect=httpx.ReadTimeout("slow"))

    with pytest.raises(nasa_client.NASAError) as excinfo:
        await nasa_client.get_apod()

    assert excinfo.value.code == "unreachable"
    assert "ReadTimeout" in str(excinfo.value)


@respx.mock
async def test_get_apod_retries_once_on_a_connection_error_then_succeeds(monkeypatch):
    monkeypatch.setattr(nasa_client, "_RETRY_BACKOFF_SECONDS", 0)
    route = respx.get(FEED).mock(side_effect=[httpx.ConnectError("refused"), httpx.Response(200, json=[IMAGE_ENTRY])])

    result = await nasa_client.get_apod()

    assert result["date"] == "2026-12-05"
    assert route.call_count == 2


@respx.mock
async def test_get_apod_retries_once_on_a_5xx_then_succeeds(monkeypatch):
    monkeypatch.setattr(nasa_client, "_RETRY_BACKOFF_SECONDS", 0)
    route = respx.get(FEED).mock(side_effect=[httpx.Response(503), httpx.Response(200, json=[IMAGE_ENTRY])])

    result = await nasa_client.get_apod()

    assert result["date"] == "2026-12-05"
    assert route.call_count == 2


@respx.mock
async def test_get_apod_does_not_retry_a_429_and_reports_retry_after(monkeypatch):
    monkeypatch.setattr(nasa_client, "_RETRY_BACKOFF_SECONDS", 0)
    route = respx.get(FEED).mock(return_value=httpx.Response(429, headers={"Retry-After": "3600"}))

    with pytest.raises(nasa_client.NASAError) as excinfo:
        await nasa_client.get_apod()

    assert route.call_count == 1
    assert excinfo.value.code == "rate_limited"
    assert excinfo.value.retry_after == 3600


@respx.mock
async def test_get_apod_does_not_retry_on_a_non_retryable_4xx(monkeypatch):
    monkeypatch.setattr(nasa_client, "_RETRY_BACKOFF_SECONDS", 0)
    route = respx.get(f"{FEED}/991301").mock(return_value=httpx.Response(400))

    with pytest.raises(nasa_client.NASAError, match="HTTP 400"):
        await nasa_client.get_apod("1999-13-01")

    assert route.call_count == 1


@respx.mock
async def test_get_apod_raises_after_exhausting_retries(monkeypatch):
    monkeypatch.setattr(nasa_client, "_RETRY_BACKOFF_SECONDS", 0)
    route = respx.get(FEED).mock(return_value=httpx.Response(503))

    with pytest.raises(nasa_client.NASAError):
        await nasa_client.get_apod()

    assert route.call_count == nasa_client._MAX_ATTEMPTS


def test_display_image_url_only_resizes_nasas_image_service():
    assert nasa_client.display_image_url("https://example.com/a.jpg") == "https://example.com/a.jpg"
    assert nasa_client.display_image_url(None) is None


@respx.mock
async def test_fetch_image_rejects_a_link_that_now_serves_html():
    respx.get("https://apod.nasa.gov/apod/image/old.jpg").mock(
        return_value=httpx.Response(301, headers={"Location": "https://science.nasa.gov/apod/"})
    )
    respx.get("https://science.nasa.gov/apod/").mock(
        return_value=httpx.Response(200, text="<html></html>", headers={"content-type": "text/html; charset=utf-8"})
    )

    with pytest.raises(nasa_client.NASAError, match="no longer serves an image"):
        await nasa_client.fetch_image("https://apod.nasa.gov/apod/image/old.jpg")


@respx.mock
async def test_fetch_image_returns_bytes_and_type():
    respx.get("https://example.com/a.jpg").mock(
        return_value=httpx.Response(200, content=b"jpeg-bytes", headers={"content-type": "image/jpeg"})
    )

    assert await nasa_client.fetch_image("https://example.com/a.jpg") == (b"jpeg-bytes", "image/jpeg")
