"""Space Watch: asteroids passing Earth this week, plus space weather.

Asteroids come from NASA's NeoWs feed and space weather (solar flares, coronal
mass ejections, geomagnetic storms) from DONKI. Both need the household's
NASA key (`nasa_api_key` in Settings). Each half fails on its own: when DONKI
is down the asteroids still show, and the other way round. See
app.integrations.nasa_open_api_client for caching and rate-limit handling.
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

from app.config import effective_settings
from app.integrations import nasa_open_api_client as nasa
from app.plugins.base import Plugin, ToolDef
from app.plugins.health import error_fields

logger = logging.getLogger(__name__)

_SUMMARY_ASTEROID_COUNT = 8
_SPACE_WEATHER_DAYS = 7
_DETAIL_NOTIFICATION_COUNT = 10
_NOTIFICATION_SUMMARY_CHARS = 280

# Solar flare classes, weakest to strongest; each step is ten times the last.
_FLARE_CLASSES = "ABCMX"
# M-class and up can cause radio blackouts on Earth's daylit side.
_NOTABLE_FLARE_RANK = _FLARE_CLASSES.index("M")
# NOAA's geomagnetic storm scale starts at Kp 5 (G1) and tops out at Kp 9 (G5).
_STORM_MIN_KP = 5

_NOT_CONFIGURED_MESSAGE = "Add a NASA API key in Settings to use Space Watch"


def _flare_rank(class_type: str | None) -> tuple[int, float]:
    if not class_type:
        return (-1, 0.0)
    letter = class_type[:1].upper()
    try:
        magnitude = float(class_type[1:])
    except ValueError:
        magnitude = 0.0
    return (_FLARE_CLASSES.index(letter) if letter in _FLARE_CLASSES else -1, magnitude)


def g_scale(kp: float | None) -> str | None:
    """NOAA G-scale label for a Kp index, or None below storm level."""
    if kp is None or kp < _STORM_MIN_KP:
        return None
    return f"G{min(5, int(kp) - _STORM_MIN_KP + 1)}"


def _flare(event: dict[str, Any]) -> dict[str, Any]:
    return {
        "class_type": event.get("classType"),
        "begin_at": event.get("beginTime"),
        "peak_at": event.get("peakTime") or event.get("beginTime"),
        "source_location": event.get("sourceLocation") or None,
        "link": event.get("link"),
    }


def _cme(event: dict[str, Any]) -> dict[str, Any]:
    analyses = [a for a in event.get("cmeAnalyses") or [] if isinstance(a, dict)]
    accurate = [a for a in analyses if a.get("isMostAccurate")] or analyses
    speed = accurate[0].get("speed") if accurate else None
    return {
        "start_at": event.get("startTime"),
        "source_location": event.get("sourceLocation") or None,
        "speed_kps": speed if isinstance(speed, (int, float)) else None,
        "note": event.get("note") or None,
        "link": event.get("link"),
    }


def _storm(event: dict[str, Any]) -> dict[str, Any]:
    kps = [k.get("kpIndex") for k in event.get("allKpIndex") or [] if isinstance(k.get("kpIndex"), (int, float))]
    max_kp = max(kps) if kps else None
    return {"start_at": event.get("startTime"), "max_kp": max_kp, "g_scale": g_scale(max_kp), "link": event.get("link")}


def _notification(event: dict[str, Any]) -> dict[str, Any]:
    body = str(event.get("messageBody") or "")
    match = re.search(r"##\s*Summary:?\s*(.+?)(?:\n\s*##|\Z)", body, re.DOTALL)
    summary = " ".join((match.group(1) if match else body).split())
    if len(summary) > _NOTIFICATION_SUMMARY_CHARS:
        summary = summary[: _NOTIFICATION_SUMMARY_CHARS - 1].rstrip() + "…"
    return {
        "type": event.get("messageType"),
        "issued_at": event.get("messageIssueTime"),
        "url": event.get("messageURL"),
        "summary": summary,
    }


def _latest(events: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    return sorted(events, key=lambda e: e.get(key) or "", reverse=True)


def summarize_space_weather(
    flares: list[dict[str, Any]], cmes: list[dict[str, Any]], storms: list[dict[str, Any]]
) -> dict[str, Any]:
    strongest = max(flares, key=lambda f: _flare_rank(f["class_type"]), default=None)
    kps = [s["max_kp"] for s in storms if s["max_kp"] is not None]
    max_kp = max(kps) if kps else None
    notable_flare = strongest is not None and _flare_rank(strongest["class_type"])[0] >= _NOTABLE_FLARE_RANK
    return {
        "days": _SPACE_WEATHER_DAYS,
        "flare_count": len(flares),
        "strongest_flare": strongest,
        "latest_flare": flares[0] if flares else None,
        "cme_count": len(cmes),
        "storm_count": len(storms),
        "max_kp": max_kp,
        "g_scale": g_scale(max_kp),
        "quiet": not notable_flare and g_scale(max_kp) is None,
    }


class SpaceWatchPlugin(Plugin):
    id = "space_watch"
    name = "Space Watch"
    refresh_interval_seconds = 1800
    default_layout: ClassVar[dict[str, int]] = {"colSpan": 2, "rowSpan": 1}
    default_settings: ClassVar[dict[str, Any]] = {"title": "Space Watch"}

    @property
    def title(self) -> str:
        return self.config["settings"].get("title") or self.name

    @staticmethod
    async def _api_key() -> str | None:
        return (await effective_settings()).get("nasa_api_key") or None

    @staticmethod
    def _today() -> datetime:
        return datetime.now(UTC)

    async def _asteroids(self, key: str) -> tuple[list[dict[str, Any]], nasa.NASAApiError | None]:
        now = self._today()
        start = now.date()
        end = start + timedelta(days=nasa.NEO_FEED_MAX_DAYS - 1)
        try:
            approaches = await nasa.get_neo_feed(key, start, end)
        except nasa.NASAApiError as exc:
            logger.warning("Could not fetch NeoWs feed for widget '%s': %s", self.id, exc)
            return [], exc
        # Today's feed includes asteroids that already passed this morning.
        cutoff = now.isoformat().replace("+00:00", "Z")
        upcoming = [a for a in approaches if not a["close_approach_at"] or a["close_approach_at"] >= cutoff]
        return upcoming, None

    async def _space_weather_events(
        self, key: str
    ) -> tuple[
        tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]] | None, nasa.NASAApiError | None
    ]:
        end = self._today().date()
        start = end - timedelta(days=_SPACE_WEATHER_DAYS - 1)
        try:
            raw_flares, raw_cmes, raw_storms = await asyncio.gather(
                nasa.get_donki(key, "FLR", start, end),
                nasa.get_donki(key, "CME", start, end),
                nasa.get_donki(key, "GST", start, end),
            )
        except nasa.NASAApiError as exc:
            logger.warning("Could not fetch DONKI space weather for widget '%s': %s", self.id, exc)
            return None, exc
        flares = _latest([_flare(e) for e in raw_flares], "peak_at")
        cmes = _latest([_cme(e) for e in raw_cmes], "start_at")
        storms = _latest([_storm(e) for e in raw_storms], "start_at")
        return (flares, cmes, storms), None

    async def _collect(self, *, detail: bool) -> dict[str, Any]:
        result: dict[str, Any] = {"title": self.title, "configured": False, "asteroids": [], "space_weather": None}
        key = await self._api_key()
        if not key:
            return {**result, **error_fields(_NOT_CONFIGURED_MESSAGE, "misconfigured")}
        result["configured"] = True

        (asteroids, asteroid_error), (events, weather_error) = await asyncio.gather(
            self._asteroids(key), self._space_weather_events(key)
        )
        result["asteroid_count"] = len(asteroids)
        result["hazardous_count"] = sum(1 for a in asteroids if a["hazardous"])
        result["asteroids"] = asteroids if detail else asteroids[:_SUMMARY_ASTEROID_COUNT]
        if events is not None:
            flares, cmes, storms = events
            result["space_weather"] = summarize_space_weather(flares, cmes, storms)
            if detail:
                result.update({"flares": flares, "cmes": cmes, "storms": storms})

        if asteroid_error and weather_error:
            # Nothing to show: surface it as the tile's error.
            result.update(error_fields(str(asteroid_error), asteroid_error.code, str(weather_error)))  # type: ignore[arg-type]
        elif asteroid_error:
            result["asteroids_error"] = str(asteroid_error)
        elif weather_error:
            result["space_weather_error"] = str(weather_error)
        return result

    async def get_summary(self) -> dict[str, Any]:
        return await self._collect(detail=False)

    async def get_detail(self) -> dict[str, Any]:
        result = await self._collect(detail=True)
        result.setdefault("flares", [])
        result.setdefault("cmes", [])
        result.setdefault("storms", [])
        result["notifications"] = []
        key = await self._api_key()
        if key:
            end = self._today().date()
            start = end - timedelta(days=_SPACE_WEATHER_DAYS - 1)
            try:
                raw = await nasa.get_donki(key, "notifications", start, end)
            except nasa.NASAApiError as exc:
                result["notifications_error"] = str(exc)
            else:
                notes = _latest([_notification(e) for e in raw], "issued_at")
                result["notifications"] = notes[:_DETAIL_NOTIFICATION_COUNT]
        return result

    def get_ai_tools(self) -> list[ToolDef]:
        async def space_watch() -> dict[str, Any]:
            return await self.get_summary()

        return [
            ToolDef(
                name=f"get_space_watch_{self.id}",
                description=(
                    "Get asteroids passing close to Earth in the next seven days (nearest first, distances in "
                    "lunar distances, LD) and this week's space weather: solar flares, coronal mass ejections "
                    "and geomagnetic storms (max Kp and NOAA G-scale)."
                ),
                parameters={"type": "object", "properties": {}},
                handler=space_watch,
            )
        ]
