"""NASA Astronomy Picture of the Day plugin: a fun, low-maintenance kiosk
filler in the same spirit as Photos, backed by NASA's keyless apod-basic feed
on science.nasa.gov (see app.integrations.nasa_client).

Two things keep it working when NASA won't answer:

- **Backoff.** After any failure the plugin stops calling NASA until
  Retry-After has passed (or for a fixed pause when NASA didn't say),
  instead of retrying on every tile refresh.
- **Its own copy of the picture.** The last good APOD is persisted to SQLite,
  and its image is downloaded to NASA_APOD_IMAGE_DIR and served from
  /api/nasa_apod/images/. Hotlinked NASA URLs don't stay valid: when APOD
  moved to science.nasa.gov in 2026, every old apod.nasa.gov image link
  started redirecting to an HTML page.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import mimetypes
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar

from app import config
from app.integrations import nasa_client
from app.plugins.base import Plugin
from app.plugins.health import error_fields
from app.storage import db
from app.storage.cache import cache

logger = logging.getLogger(__name__)

# APOD only updates roughly once a day — no point polling more often than
# this.
_REFRESH_INTERVAL_SECONDS = 21600  # 6 hours

# How long to leave the API alone after a failure. A 429's Retry-After wins
# (capped at a day); otherwise these fixed pauses apply.
_BACKOFF_KEY = "nasa_apod:backoff"
_RATE_LIMITED_PAUSE_SECONDS = 60 * 60
_FAILURE_PAUSE_SECONDS = 15 * 60
_MAX_PAUSE_SECONDS = 24 * 60 * 60

# A picture link that didn't serve an image isn't retried for this long.
_BAD_IMAGE_KEY = "nasa_apod:bad_image:"
_BAD_IMAGE_RETRY_SECONDS = 6 * 60 * 60
# Keep about two weeks of pictures; one a day, a few hundred KB each.
_IMAGES_TO_KEEP = 14

IMAGE_NAME_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}-[0-9a-f]{12}\.[a-z0-9]+$")


def image_dir() -> Path:
    return config.NASA_APOD_IMAGE_DIR


def _image_stem(date: str, source_url: str) -> str:
    return f"{date}-{hashlib.sha1(source_url.encode()).hexdigest()[:12]}"


def _find_cached_image(stem: str) -> str | None:
    directory = image_dir()
    if not directory.is_dir():
        return None
    for path in directory.glob(f"{stem}.*"):
        if IMAGE_NAME_PATTERN.fullmatch(path.name):
            return path.name
    return None


def _write_image(stem: str, content: bytes, content_type: str) -> str:
    extension = (mimetypes.guess_extension(content_type) or ".img").lstrip(".")
    directory = image_dir()
    directory.mkdir(parents=True, exist_ok=True)
    name = f"{stem}.{extension}"
    tmp = directory / f".{name}.tmp"
    tmp.write_bytes(content)
    tmp.replace(directory / name)
    # Names start with the ISO date, so a reverse sort is newest first.
    for old in sorted(directory.glob("*-*.*"), key=lambda p: p.name, reverse=True)[_IMAGES_TO_KEEP:]:
        old.unlink(missing_ok=True)
    return name


def _format_wait(seconds: float) -> str:
    if seconds >= 90 * 60:
        return f"{round(seconds / 3600)} h"
    return f"{max(1, round(seconds / 60))} min"


class NASAApodPlugin(Plugin):
    id = "nasa_apod"
    name = "NASA Astronomy Picture of the Day"
    refresh_interval_seconds = _REFRESH_INTERVAL_SECONDS
    default_settings: ClassVar[dict[str, Any]] = {"title": "Astronomy Picture of the Day"}

    @property
    def title(self) -> str:
        return self.config["settings"].get("title", self.name)

    async def _fetch(self) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """Today's APOD (or the last good one), plus error fields when the
        live API couldn't be used."""
        todays = await self._todays_persisted_fetch()
        if todays is not None:
            return todays, None

        backoff = cache.get(_BACKOFF_KEY)
        if backoff is not None:
            remaining = backoff["until"] - time.time()
            if remaining > 0:
                errors = error_fields(
                    f"{backoff['message']}; trying again in {_format_wait(remaining)}",
                    backoff["code"],
                    backoff["detail"],
                )
                return await self._fallback_to_last_good(), errors

        try:
            apod = await nasa_client.get_apod()
        except nasa_client.NASAError as exc:
            logger.warning("Could not fetch NASA APOD for widget '%s': %s", self.id, exc)
            return await self._fallback_to_last_good(), self._start_backoff(exc)

        cache.delete(_BACKOFF_KEY)
        await self._persist(apod)
        return {**apod, "stale": False}, None

    def _start_backoff(self, exc: nasa_client.NASAError) -> dict[str, Any]:
        if exc.code == "rate_limited":
            pause = exc.retry_after or _RATE_LIMITED_PAUSE_SECONDS
            message = "NASA's picture feed is rate limiting requests"
        else:
            pause = _FAILURE_PAUSE_SECONDS
            message = "NASA's picture service is unavailable"
        pause = max(1.0, min(float(pause), _MAX_PAUSE_SECONDS))
        cache.set(
            _BACKOFF_KEY,
            {"until": time.time() + pause, "message": message, "code": exc.code, "detail": str(exc)},
            int(pause) + 1,
        )
        return error_fields(f"{message}; trying again in {_format_wait(pause)}", exc.code, str(exc))  # type: ignore[arg-type]

    async def _todays_persisted_fetch(self) -> dict[str, Any] | None:
        """Today's APOD, if we already fetched and persisted it earlier —
        APOD only changes once/day, so once we have today's picture there's
        no reason to call the live API again, even across a backend restart
        (which wipes the in-memory response cache but not this SQLite row).
        """
        last_good = await asyncio.to_thread(db.latest_nasa_apod_fetch, self.id)
        if last_good is None or last_good.get("date") != datetime.now(UTC).date().isoformat():
            return None
        last_good.pop("fetched_at")
        return {**last_good, "stale": False}

    async def _persist(self, apod: dict[str, Any]) -> None:
        try:
            await asyncio.to_thread(db.record_nasa_apod_fetch, self.id, apod)
        except Exception:
            # A DB write failure must never fail a request that already has
            # a perfectly good picture to show.
            logger.warning("Could not persist NASA APOD fetch for widget '%s'", self.id, exc_info=True)

    async def _fallback_to_last_good(self) -> dict[str, Any] | None:
        last_good = await asyncio.to_thread(db.latest_nasa_apod_fetch, self.id)
        if last_good is None:
            return None
        fetched_at = last_good.pop("fetched_at")
        return {**last_good, "stale": True, "fetched_at": fetched_at}

    async def _cached_image(self, apod: dict[str, Any]) -> tuple[str | None, bool]:
        """Our own copy of the picture: (file name or None, whether the
        source link is known not to serve an image)."""
        source = apod.get("url") if apod.get("media_type") == "image" else apod.get("thumbnail_url")
        date = apod.get("date")
        if not source or not isinstance(date, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            return None, False
        stem = _image_stem(date, source)
        existing = await asyncio.to_thread(_find_cached_image, stem)
        if existing:
            return existing, False
        if cache.get(_BAD_IMAGE_KEY + source):
            return None, True
        try:
            content, content_type = await nasa_client.fetch_image(source)
        except nasa_client.NASAError as exc:
            logger.warning("Could not cache the APOD picture for widget '%s': %s", self.id, exc)
            if exc.code == "unreachable":
                return None, False
            cache.set(_BAD_IMAGE_KEY + source, True, _BAD_IMAGE_RETRY_SECONDS)
            return None, True
        try:
            return await asyncio.to_thread(_write_image, stem, content, content_type), False
        except OSError:
            logger.warning("Could not write the APOD picture for widget '%s'", self.id, exc_info=True)
            return None, False

    async def get_summary(self) -> dict[str, Any]:
        apod, errors = await self._fetch()
        if apod is None:
            return {"title": self.title, "available": False, **(errors or {})}
        cached_image, source_is_bad = await self._cached_image(apod)
        thumbnail_url = apod["url"] if apod["media_type"] == "image" else apod["thumbnail_url"]
        summary = {
            "title": self.title,
            "available": True,
            "apod_title": apod["title"],
            "date": apod["date"],
            "media_type": apod["media_type"],
            "thumbnail_url": None if source_is_bad else thumbnail_url,
            "cached_image": cached_image,
            "stale": apod["stale"],
            **(errors or {}),
        }
        if apod["stale"]:
            summary["fetched_at"] = apod["fetched_at"]
        return summary

    async def get_detail(self) -> dict[str, Any]:
        apod, errors = await self._fetch()
        if apod is None:
            return {"title": self.title, "available": False, **(errors or {})}
        cached_image, _ = await self._cached_image(apod)
        detail = {**apod, "apod_title": apod["title"], "cached_image": cached_image}
        del detail["title"]
        return {"title": self.title, "available": True, **detail, **(errors or {})}
