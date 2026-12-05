"""NASA APOD (Astronomy Picture of the Day) HTTP client.

Reads NASA's ``apod-basic`` feed on science.nasa.gov, a WordPress REST
endpoint that needs no API key. APOD moved to science.nasa.gov in autumn
2026; the old api.nasa.gov/planetary/apod service, which scraped the old
apod.nasa.gov pages, began timing out and answering 503 and was archived on
2026-12-01, so a key there no longer helps.

The feed's text fields are HTML and its ``url`` is the article page, not the
picture, so ``get_apod`` cleans everything up into the plain shape the
plugin has always stored.
"""

from __future__ import annotations

import asyncio
import html
import logging
import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

logger = logging.getLogger(__name__)

FEED_URL = "https://science.nasa.gov/wp-json/wp/v2/apod-basic"
_TIMEOUT_SECONDS = 15

# One retry smooths over transient blips (a dropped connection, a momentary
# 5xx). A 429 is never retried: an immediate retry only digs deeper.
_MAX_ATTEMPTS = 2
_RETRY_BACKOFF_SECONDS = 0.5
_RETRYABLE_STATUS_CODES = {500, 502, 503, 504}

# NASA's image service resizes on request (?w=), but won't change format: a
# full-size APOD can be a 15 MB PNG. 1600 px wide is plenty for a tile or a
# kiosk screen and keeps the cached copy to a few MB.
_DISPLAY_WIDTH = 1600
_DYNAMIC_IMAGE_HOST = "assets.science.nasa.gov"

# Pictures are cached on disk by the plugin; refuse anything implausibly big.
_MAX_IMAGE_BYTES = 15 * 1024 * 1024


class NASAError(Exception):
    """Raised when NASA's APOD feed can't be reached or gives no usable answer.

    `code` is one of the shared summary error codes (see app.plugins.health)
    and `retry_after` the seconds NASA asked us to wait, when it said.
    """

    def __init__(self, message: str, code: str = "upstream_error", retry_after: float | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.retry_after = retry_after


def _retry_after_seconds(response: httpx.Response) -> float | None:
    value = response.headers.get("Retry-After")
    try:
        return float(value) if value else None
    except ValueError:
        return None


def _plain_text(value: Any) -> str | None:
    """HTML fragment -> readable plain text."""
    if not isinstance(value, str):
        return None
    text = re.sub(r"<br\s*/?>", "\n", value, flags=re.IGNORECASE)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\s*\n\s*", "\n", text).strip()
    return text or None


def _explanation(value: Any) -> str | None:
    text = _plain_text(value)
    if text is None:
        return None
    text = re.sub(r"^Explanation:\s*", "", text)
    # The page's "Tomorrow's picture: ..." teaser isn't part of the story.
    text = re.split(r"\n?Tomorrow's picture:", text)[0]
    return " ".join(text.split()) or None


def _credit(value: Any) -> str | None:
    text = _plain_text(value)
    if text is None:
        return None
    return " ".join(re.sub(r"^(Image\s+|Video\s+)?Credits?(\s*&\s*Copyright)?:\s*", "", text).split()) or None


def display_image_url(url: str | None) -> str | None:
    """`url` sized for display, when it's on NASA's resizing image service."""
    if not url:
        return None
    parts = urlsplit(url)
    if parts.hostname != _DYNAMIC_IMAGE_HOST:
        return url
    query = [(k, v) for k, v in parse_qsl(parts.query) if k not in ("w", "h", "fit")]
    query += [("w", str(_DISPLAY_WIDTH)), ("fit", "clip")]
    return urlunsplit(parts._replace(query=urlencode(query)))


def _feed_date(date: str) -> str:
    # The feed addresses single days as YYMMDD and rejects ISO dates.
    return date[2:4] + date[5:7] + date[8:10]


async def get_apod(date: str | None = None) -> dict[str, Any]:
    """Fetch the Astronomy Picture of the Day for `date` (ISO; defaults to
    the newest one published)."""
    if date is None:
        url, params = FEED_URL, {"per_page": "1"}
    else:
        url, params = f"{FEED_URL}/{_feed_date(date)}", {}

    for attempt in range(1, _MAX_ATTEMPTS + 1):
        is_last_attempt = attempt == _MAX_ATTEMPTS
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
                response = await client.get(url, params=params)
        except httpx.HTTPError as exc:
            if is_last_attempt:
                raise NASAError(
                    f"Could not reach NASA's APOD feed: {type(exc).__name__}: {exc}", "unreachable"
                ) from exc
            logger.debug("NASA APOD request failed (%s), retrying", exc)
            await asyncio.sleep(_RETRY_BACKOFF_SECONDS)
            continue

        if response.status_code in _RETRYABLE_STATUS_CODES and not is_last_attempt:
            logger.debug("NASA APOD feed returned HTTP %s, retrying", response.status_code)
            await asyncio.sleep(_RETRY_BACKOFF_SECONDS)
            continue
        break

    status = response.status_code
    if status == 429:
        raise NASAError(
            "NASA's APOD feed is rate limiting requests (HTTP 429)",
            "rate_limited",
            retry_after=_retry_after_seconds(response),
        )
    if status >= 400:
        raise NASAError(f"NASA's APOD feed returned HTTP {status}")

    try:
        body = response.json()
    except ValueError as exc:
        raise NASAError(f"NASA's APOD feed returned a non-JSON response (HTTP {status})") from exc
    if isinstance(body, list):
        body = body[0] if body else None
    if not isinstance(body, dict) or not body.get("date"):
        raise NASAError("NASA's APOD feed returned no picture")

    full_image = body.get("hdurl") or None
    image = display_image_url(full_image)
    return {
        "title": _plain_text(body.get("title")),
        "explanation": _explanation(body.get("explanation")),
        # `url` stays "the picture at display size", as it was with the old
        # API on image days; `page_url` is NASA's article for the day.
        "url": image,
        "hdurl": full_image,
        "thumbnail_url": image,
        "page_url": body.get("permalink") or body.get("url"),
        # Video days have no embeddable player in this feed, only a still
        # and the article page that plays it.
        "media_type": body.get("media_type") or "image",
        "date": body.get("date"),
        "copyright": _credit(body.get("copyright") or body.get("credit")),
        "alt": _plain_text(body.get("alt")),
    }


async def fetch_image(url: str) -> tuple[bytes, str]:
    """Download an APOD picture so the plugin can keep its own copy.

    Raises NASAError when the URL doesn't answer with an image: links from
    before the move to science.nasa.gov now redirect to an HTML page, so a
    200 alone isn't proof of a picture.
    """
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS, follow_redirects=True) as client:
            response = await client.get(url)
    except httpx.HTTPError as exc:
        raise NASAError(f"Could not download the APOD picture: {exc}", "unreachable") from exc
    if response.status_code >= 400:
        raise NASAError(f"The APOD picture returned HTTP {response.status_code}")
    content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
    if not content_type.startswith("image/"):
        raise NASAError(f"The APOD picture link no longer serves an image ({content_type or 'no content type'})")
    if len(response.content) > _MAX_IMAGE_BYTES:
        raise NASAError("The APOD picture is too large to cache")
    return response.content, content_type
