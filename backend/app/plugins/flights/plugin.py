"""Flights plugin, backed by adsb.lol's public ADS-B feed (no API key required)."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime
from typing import Any, ClassVar

import httpx

from app.config import effective_settings
from app.i18n import t
from app.plugins.base import Plugin, ToolDef
from app.plugins.flights.aircraft import lookup_aircraft
from app.plugins.flights.airlines import lookup
from app.plugins.flights.geo import is_route_plausible
from app.plugins.health import code_for_status, error_fields
from app.storage.cache import cache

logger = logging.getLogger(__name__)

ADSB_URL = "https://api.adsb.lol/v2/point/{lat}/{lon}/{radius_nm}"
ROUTESET_URL = "https://api.adsb.lol/api/0/routeset"
ADSBDB_CALLSIGN_URL = "https://api.adsbdb.com/v0/callsign/{callsign}"
ADSBDB_AIRCRAFT_URL = "https://api.adsbdb.com/v0/aircraft/{hex}"
HEXDB_ROUTE_URL = "https://hexdb.io/api/v1/route/iata/{callsign}"
HEXDB_AIRPORT_URL = "https://hexdb.io/api/v1/airport/iata/{iata}"
PLANESPOTTERS_URL = "https://api.planespotters.net/pub/photos/reg/{reg}"

# adsb.lol's routeset endpoint silently returns a 201 with an empty body
# unless the request's Referer points at an adsb.lol-family site (confirmed
# live -- User-Agent turned out *not* to be the gate, despite looking like
# one). A browser-like User-Agent is sent too since it costs nothing and
# some deployments may check it, but Referer is the header that actually
# matters. Applied to every request this plugin makes, not just routeset,
# in case the point endpoint ever gets the same treatment.
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
    "Referer": "https://globe.adsb.lol/",
}

_PLANESPOTTERS_HEADERS = {
    "User-Agent": "TiloraDashboard/1.0 (+https://github.com/tilora/tilora; support@tilora.local)",
}

_FLIGHT_CAP = 100
_MAX_UNCACHED_ENRICHMENTS = 30
_ENRICHMENT_TIMEOUT_SECONDS = 5.0
_SINGLE_REQUEST_TIMEOUT = 2.0

# Route/photo lookups fan out one request per uncached flight (up to
# _MAX_UNCACHED_ENRICHMENTS, and hexdb.io needs two requests per route -- one per airport),
# all launched concurrently via asyncio.gather. Uncapped, a busy airspace
# near a major hub could burst 100-200 simultaneous connections to a single
# free third-party API from one widget refresh, risking fd/memory pressure
# on a Pi-class host and a household-wide rate-limit ban from these APIs
# (same class of concern as hdhomerun.py's ffmpeg concurrency cap). Capped
# per-host rather than with one shared semaphore so a slow/rate-limited host
# doesn't stall lookups against the others.
_ADSBDB_SEMAPHORE = asyncio.Semaphore(10)
_HEXDB_SEMAPHORE = asyncio.Semaphore(10)
_PLANESPOTTERS_SEMAPHORE = asyncio.Semaphore(10)

# ADS-B emitter category -> our four-bucket aircraft classification. A2
# (15,500-75,000 lbs) is inherently ambiguous between a regional turboprop
# and a regional jet without a full aircraft-type database; bucketed as
# "jet" since regional jets are the more common case. No category at all
# (aircraft not broadcasting ADS-B v2 category) -> "unknown"; a known code
# outside these buckets (glider, balloon, UAV, ground vehicle, ...) ->
# "other".
_CATEGORY_KIND: dict[str, str] = {
    "A1": "prop",
    "A2": "jet",
    "A3": "jet",
    "A4": "jet",
    "A5": "jet",
    "A6": "jet",
    "A7": "helicopter",
}

_ROUTE_CACHE_TTL_FOUND_SECONDS = 6 * 60 * 60  # 6h — matches tar1090's own route-cache lifetime
_ROUTE_CACHE_TTL_NOT_FOUND_SECONDS = 30 * 60  # 30min — retry routeless flights periodically without
# hammering APIs every 90s poll for callsigns that are unlikely to ever have a filed route (most GA).

_PHOTO_CACHE_TTL_FOUND_SECONDS = 7 * 24 * 60 * 60  # 7 days — aircraft registration photos rarely change
_PHOTO_CACHE_TTL_NOT_FOUND_SECONDS = 24 * 60 * 60  # 24h — retry unfound photos after a day

_AIRPORT_CACHE_TTL_FOUND_SECONDS = 30 * 24 * 60 * 60  # 30 days — airport coordinates don't move
_AIRPORT_CACHE_TTL_NOT_FOUND_SECONDS = 24 * 60 * 60  # 24h — retry unfound airports after a day

# How long a last-known-good flight list stays usable as a fallback when the
# ADS-B feed itself (not just route/photo enrichment) is unreachable. Kept
# in the same in-memory `cache` singleton as everything else above rather
# than persisted to SQLite like nasa_apod/artificial_analysis's equivalent
# fallback: this plugin polls every 90s (vs. their 6h/24h), and a flight's
# position is actively wrong after ~30min anyway, so there's nothing to gain
# from surviving a backend restart the way a still-accurate APOD picture
# does. 30min covers a handful of missed polls during a blip without ever
# showing meaningfully stale positions.
_LAST_GOOD_CACHE_TTL_SECONDS = 30 * 60

# One adsb.lol fetch is shared by everything asking about the same
# (lat, lon, radius) within this window: the tile summary, the detail view,
# the screensaver, and other household members at the same location. Without
# it each of those fetched separately, which is what got us rate limited.
_FRESH_CACHE_TTL_SECONDS = 60

# adsb.lol's published limits (https://www.adsb.lol/docs/open-data/api/):
# 500 requests/day per IP without a key, 1,000 with a free key from
# adsb.lol/request, more for feeders and sponsors. Going over earns a 429
# with Retry-After, and every response carries x-ratelimit-limit /
# -remaining / -reset, so the budget below follows whatever limit adsb.lol
# says applies to us instead of hard-coding one.
#
# Every adsb.lol request (the point feed and the routeset fallback) spends
# from one token bucket shared by all widgets, users and locations. It
# refills at _BUDGET_SHARE of the daily limit spread evenly over the day,
# leaving headroom for anything else on the same IP and for restarts (which
# refill the small burst). When the bucket is empty the last good result is
# served as-is: a tile refresh never turns into a request we can't afford.
_DEFAULT_DAILY_LIMIT = 500
_BUDGET_SHARE = 0.9
_BUDGET_BURST = 5.0
_BUDGET_KEY = "flights:budget"
_BUDGET_TTL_SECONDS = 2 * 24 * 60 * 60
# Stop early when adsb.lol says this few requests are left in its window.
_LIMIT_RESERVE = 10
# Results older than this are flagged stale even when the reason is our own
# pacing rather than a failure.
_STALE_AFTER_SECONDS = 10 * 60

# Backoff after adsb.lol answers 429/5xx, or reports the daily limit is
# nearly spent. A 429 waits out Retry-After (or x-ratelimit-reset) in full,
# up to a day, since the window is daily; a 5xx doubles from the minimum up
# to the cap. Stored in the shared TTL cache so it expires on its own.
_BACKOFF_MIN_SECONDS = 60
_BACKOFF_MAX_SECONDS = 600
_RATE_LIMIT_MAX_SECONDS = 24 * 60 * 60
_BACKOFF_UNTIL_KEY = "flights:backoff:until"
_BACKOFF_LEVEL_KEY = "flights:backoff:level"

_fetch_locks: dict[str, asyncio.Lock] = {}


class FlightFeedBackoffError(Exception):
    """Raised instead of calling adsb.lol while a backoff is in force."""

    def __init__(self, remaining_seconds: float) -> None:
        super().__init__(f"adsb.lol backoff in force for another {remaining_seconds:.0f}s")
        self.remaining_seconds = remaining_seconds


class FlightFeedBudgetError(Exception):
    """Raised instead of calling adsb.lol when our request budget is spent."""

    def __init__(self, wait_seconds: float) -> None:
        super().__init__(f"adsb.lol request budget spent; next request in {wait_seconds:.0f}s")
        self.wait_seconds = wait_seconds


def _budget_state() -> dict[str, float]:
    now = time.monotonic()
    state = cache.get(_BUDGET_KEY) or {"tokens": _BUDGET_BURST, "at": now, "limit": _DEFAULT_DAILY_LIMIT}
    rate = state["limit"] * _BUDGET_SHARE / 86400
    return {**state, "tokens": min(_BUDGET_BURST, state["tokens"] + (now - state["at"]) * rate), "at": now}


def _take_request_token(*, keep: float = 0.0) -> bool:
    """Spend one request from the shared budget, if at least `keep` more
    would still be left afterwards."""
    state = _budget_state()
    allowed = state["tokens"] >= 1 + keep
    if allowed:
        state["tokens"] -= 1
    cache.set(_BUDGET_KEY, state, _BUDGET_TTL_SECONDS)
    return allowed


def _seconds_until_token() -> float:
    state = _budget_state()
    rate = state["limit"] * _BUDGET_SHARE / 86400
    return max(0.0, (1 - state["tokens"]) / rate)


def _header_int(response: httpx.Response, name: str) -> int | None:
    # x-ratelimit-limit looks like "500, 500;w=86400": the first number is
    # the one that applies.
    raw = response.headers.get(name, "").split(",")[0].split(";")[0].strip()
    try:
        return int(float(raw))
    except ValueError:
        return None


def _note_rate_limit_headers(response: httpx.Response) -> None:
    """Size the budget to adsb.lol's stated limit, and stop until its window
    resets when it says the limit is nearly spent."""
    limit = _header_int(response, "x-ratelimit-limit")
    if limit and limit > 0:
        state = _budget_state()
        if state["limit"] != limit:
            state["limit"] = float(limit)
            cache.set(_BUDGET_KEY, state, _BUDGET_TTL_SECONDS)
    remaining = _header_int(response, "x-ratelimit-remaining")
    reset = _header_int(response, "x-ratelimit-reset")
    if response.status_code < 400 and remaining is not None and remaining <= _LIMIT_RESERVE and reset:
        logger.warning("adsb.lol reports %s requests left today; pausing until its limit resets", remaining)
        _set_backoff(min(float(reset), _RATE_LIMIT_MAX_SECONDS))


def _backoff_remaining() -> float:
    until = cache.get(_BACKOFF_UNTIL_KEY)
    if until is None:
        return 0.0
    return max(0.0, until - time.monotonic())


def _set_backoff(delay: float) -> float:
    delay = max(1.0, delay)
    cache.set(_BACKOFF_UNTIL_KEY, time.monotonic() + delay, int(delay) + 1)
    return delay


def _start_backoff(response: httpx.Response) -> float:
    if response.status_code == 429:
        wait = _header_int(response, "Retry-After") or _header_int(response, "x-ratelimit-reset")
        if wait is None:
            level = cache.get(_BACKOFF_LEVEL_KEY) or 0
            wait = _BACKOFF_MIN_SECONDS * (2**level)
            cache.set(_BACKOFF_LEVEL_KEY, level + 1, _RATE_LIMIT_MAX_SECONDS)
        return _set_backoff(min(float(wait), _RATE_LIMIT_MAX_SECONDS))
    level = cache.get(_BACKOFF_LEVEL_KEY) or 0
    # Level memory outlives the backoff itself so a feed that keeps failing
    # right after each backoff ends keeps escalating.
    cache.set(_BACKOFF_LEVEL_KEY, level + 1, _BACKOFF_MAX_SECONDS * 2)
    return _set_backoff(min(_BACKOFF_MIN_SECONDS * (2**level), _BACKOFF_MAX_SECONDS))


def _clear_backoff() -> None:
    cache.delete(_BACKOFF_UNTIL_KEY)
    cache.delete(_BACKOFF_LEVEL_KEY)


def _format_wait(seconds: float) -> str:
    if seconds >= 90 * 60:
        return f"{round(seconds / 3600)} h"
    if seconds >= 90:
        return f"{round(seconds / 60)} min"
    return f"{max(1, round(seconds))}s"


def _feed_error_fields(exc: Exception) -> dict[str, Any]:
    """Map an adsb.lol fetch failure to the shared summary error keys."""
    if isinstance(exc, FlightFeedBackoffError):
        return error_fields(
            f"adsb.lol's request limit is used up; retrying in {_format_wait(exc.remaining_seconds)}",
            "rate_limited",
            str(exc),
        )
    if isinstance(exc, FlightFeedBudgetError):
        return error_fields(
            f"Pacing requests to stay within adsb.lol's free limit; next update in {_format_wait(exc.wait_seconds)}",
            "rate_limited",
            str(exc),
        )
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        code = code_for_status(status)
        message = (
            "adsb.lol is rate limiting requests"
            if code == "rate_limited"
            else f"The flight data feed (adsb.lol) returned HTTP {status}"
        )
        return error_fields(message, code, f"GET {exc.request.url} -> HTTP {status}")
    if isinstance(exc, httpx.TransportError):
        return error_fields(
            "Could not reach the flight data feed (adsb.lol)",
            "unreachable",
            f"{type(exc).__name__}: {exc}",
        )
    return error_fields(
        "The flight data feed (adsb.lol) returned an unexpected response",
        "upstream_error",
        f"{type(exc).__name__}: {exc}",
    )


def _altitude_ft(ac: dict[str, Any]) -> int | float | None:
    # adsb.lol reports the literal string "ground" instead of a number for
    # aircraft that haven't taken off/have landed.
    alt = ac.get("alt_baro")
    return alt if isinstance(alt, int | float) else None


def _aircraft_kind(category: str | None) -> str:
    """Classify helicopter/jet/prop/other/unknown from the ADS-B emitter
    category code alone -- see `_CATEGORY_KIND` for the accepted trade-offs.
    """
    if not category:
        return "unknown"
    return _CATEGORY_KIND.get(category.upper(), "other")


def _normalize(ac: dict[str, Any]) -> dict[str, Any]:
    raw_flight = (ac.get("flight") or "").strip()
    registration = (ac.get("r") or "").strip()
    hex_code = (ac.get("hex") or "").strip().lower()
    callsign = raw_flight or registration or hex_code.upper()
    airline = lookup(raw_flight or callsign)
    aircraft = lookup_aircraft(ac.get("t"))
    category = ac.get("category")
    return {
        "hex": hex_code or None,
        "callsign": callsign,
        "airline_code": airline["airline_code"],
        "airline_name": airline["airline_name"],
        "airline_iata": airline["airline_iata"],
        "aircraft_type": ac.get("t"),
        "aircraft_name": aircraft["name"],
        "aircraft_kind": _aircraft_kind(category),
        "category": category,
        "registration": registration or None,
        "altitude_ft": _altitude_ft(ac),
        "speed_kts": ac.get("gs"),
        "heading": ac.get("track"),
        "distance_nm": ac.get("dst"),
        "direction": ac.get("dir"),
        "latitude": ac.get("lat"),
        "longitude": ac.get("lon"),
        "origin": None,
        "destination": None,
        "photo_thumbnail_url": None,
        "photo_url": None,
        "photo_photographer": None,
        "photo_link": None,
    }


def _route_cache_key(callsign: str) -> str:
    return f"flights:route:{callsign}"


def _photo_cache_key(reg_or_hex: str) -> str:
    return f"flights:photo:{reg_or_hex.upper()}"


def _airport_cache_key(iata: str) -> str:
    return f"flights:airport:{iata.upper()}"


def _last_good_cache_key(widget_id: str, requesting_user_id: str | None) -> str:
    # settings_scope="personal" means `widget_id` alone is shared across
    # every household member's scoped instance (see scoping.py) -- their
    # requesting_user_id is what actually varies per user's own location, so
    # it has to be part of the key or one user's fallback would leak into
    # another's tile.
    return f"flights:last_good:{widget_id}:{requesting_user_id or ''}"


def _fresh_cache_key(lat: Any, lon: Any, radius: Any) -> str:
    return f"flights:fresh:{lat}:{lon}:{radius}"


def _airport_summary(airport: Any) -> dict[str, Any]:
    if not isinstance(airport, dict):
        return {"iata": None, "icao": None, "city": None, "latitude": None, "longitude": None}
    coords = _airport_coords(airport)
    return {
        "iata": airport.get("iata") or None,
        "icao": airport.get("icao"),
        "city": airport.get("location"),
        "latitude": coords[0] if coords else None,
        "longitude": coords[1] if coords else None,
    }


def _airport_coords(airport: Any) -> tuple[float, float] | None:
    """Extract (lat, lon) from a raw airport payload, if present.

    adsb.lol's routeset uses `lat`/`lon`; ADSBDB uses `latitude`/`longitude`.
    """
    if not isinstance(airport, dict):
        return None
    lat = airport.get("lat", airport.get("latitude"))
    lon = airport.get("lon", airport.get("longitude"))
    if isinstance(lat, int | float) and isinstance(lon, int | float):
        return (float(lat), float(lon))
    return None


def _route_is_plausible(
    ac_lat: float | None,
    ac_lon: float | None,
    origin_raw: dict[str, Any],
    dest_raw: dict[str, Any],
) -> bool:
    """Whether a candidate route is geographically consistent with the
    aircraft's live position -- see `app.plugins.flights.geo`.

    Both route-lookup APIs are keyed purely by callsign, with no notion of
    "today's actual flight", so they frequently return a stale/wrong route
    for a reused flight number. Fails open (treated as plausible) when
    coordinates aren't available, rather than suppressing routes we can't
    actually check.
    """
    if ac_lat is None or ac_lon is None:
        return True
    origin_coords = _airport_coords(origin_raw)
    dest_coords = _airport_coords(dest_raw)
    if origin_coords is None or dest_coords is None:
        return True
    return is_route_plausible(ac_lat, ac_lon, *origin_coords, *dest_coords)


def _parse_route(result: Any, ac_lat: float | None = None, ac_lon: float | None = None) -> dict[str, Any]:
    if not isinstance(result, dict):
        return {"origin": None, "destination": None}
    airports = result.get("_airports") or []
    if not result.get("plausible") or not isinstance(airports, list) or len(airports) < 2:
        return {"origin": None, "destination": None}
    # adsb.lol/tar1090 treat _airports[0] as origin and the last entry as
    # destination, which also covers the rare >2-entry "multihop" case.
    origin_raw, dest_raw = airports[0], airports[-1]
    if not isinstance(origin_raw, dict) or not isinstance(dest_raw, dict):
        return {"origin": None, "destination": None}
    if not _route_is_plausible(ac_lat, ac_lon, origin_raw, dest_raw):
        return {"origin": None, "destination": None}
    return {"origin": _airport_summary(origin_raw), "destination": _airport_summary(dest_raw)}


def _parse_adsbdb_airport(airport: Any) -> dict[str, Any] | None:
    if not isinstance(airport, dict):
        return None
    iata = airport.get("iata_code") or airport.get("iata") or None
    icao = airport.get("icao_code") or airport.get("icao") or None
    if not icao and not iata:
        return None
    city = airport.get("municipality") or airport.get("city") or airport.get("name") or None
    coords = _airport_coords(airport)
    return {
        "iata": iata,
        "icao": icao,
        "city": city,
        "latitude": coords[0] if coords else None,
        "longitude": coords[1] if coords else None,
    }


async def _fetch_single_adsbdb_route(
    client: httpx.AsyncClient, callsign: str, ac_lat: float | None, ac_lon: float | None
) -> dict[str, Any] | None:
    try:
        url = ADSBDB_CALLSIGN_URL.format(callsign=callsign)
        async with _ADSBDB_SEMAPHORE:
            resp = await client.get(url, headers=_HEADERS, timeout=_SINGLE_REQUEST_TIMEOUT)
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, dict):
                payload = data.get("response", {}).get("flightroute", {})
                if isinstance(payload, dict):
                    origin_raw, dest_raw = payload.get("origin"), payload.get("destination")
                    origin = _parse_adsbdb_airport(origin_raw)
                    destination = _parse_adsbdb_airport(dest_raw)
                    if origin and destination and _route_is_plausible(ac_lat, ac_lon, origin_raw, dest_raw):
                        return {"origin": origin, "destination": destination}
        elif resp.status_code == 404:
            return {"origin": None, "destination": None}
    except Exception as exc:
        logger.debug("ADSBDB lookup failed for %s: %s", callsign, exc)
    return None


_AIRPORT_NOT_FOUND: dict[str, Any] = {"iata": None, "icao": None, "latitude": None, "longitude": None}


async def _fetch_hexdb_airport(client: httpx.AsyncClient, iata: str) -> dict[str, Any] | None:
    cache_key = _airport_cache_key(iata)
    cached = cache.get(cache_key)
    if cached is not None:
        return cached if cached["latitude"] is not None else None

    try:
        url = HEXDB_AIRPORT_URL.format(iata=iata)
        async with _HEXDB_SEMAPHORE:
            resp = await client.get(url, headers=_HEADERS, timeout=_SINGLE_REQUEST_TIMEOUT)
        if resp.status_code != 200:
            cache.set(cache_key, _AIRPORT_NOT_FOUND, _AIRPORT_CACHE_TTL_NOT_FOUND_SECONDS)
            return None
        payload = resp.json()
        if not isinstance(payload, dict):
            cache.set(cache_key, _AIRPORT_NOT_FOUND, _AIRPORT_CACHE_TTL_NOT_FOUND_SECONDS)
            return None
        lat, lon = payload.get("latitude"), payload.get("longitude")
        if not isinstance(lat, int | float) or not isinstance(lon, int | float):
            cache.set(cache_key, _AIRPORT_NOT_FOUND, _AIRPORT_CACHE_TTL_NOT_FOUND_SECONDS)
            return None
        # No city/municipality field in hexdb.io's payload -- `_airport_summary`
        # reads "location" for that, which is absent here, so city comes out
        # None for hexdb-sourced airports. Acceptable: city is optional.
        result = {
            "iata": payload.get("iata") or iata,
            "icao": payload.get("icao"),
            "latitude": float(lat),
            "longitude": float(lon),
        }
        cache.set(cache_key, result, _AIRPORT_CACHE_TTL_FOUND_SECONDS)
        return result
    except Exception as exc:
        logger.debug("hexdb.io airport lookup failed for %s: %s", iata, exc)
        return None


async def _fetch_single_hexdb_route(
    client: httpx.AsyncClient, callsign: str, ac_lat: float | None, ac_lon: float | None
) -> dict[str, Any] | None:
    """Third fallback route source, tried after ADSBDB and adsb.lol's
    routeset both fail to resolve a callsign. Unlike `_route_is_plausible`,
    this fails *closed*: hexdb.io is the lowest-confidence source of the
    three (crowdsourced, keyed by callsign the same way, equally prone to
    stale flight-number reuse) so a route from it is only trusted when we
    can actually verify it against the aircraft's live position.
    """
    try:
        url = HEXDB_ROUTE_URL.format(callsign=callsign)
        async with _HEXDB_SEMAPHORE:
            resp = await client.get(url, headers=_HEADERS, timeout=_SINGLE_REQUEST_TIMEOUT)
        if resp.status_code != 200:
            return None
        data = resp.json()
        if not isinstance(data, dict):
            return None
        route = (data.get("route") or "").strip()
        legs = [code.strip() for code in route.split("-") if code.strip()]
        if len(legs) < 2:
            return None
        origin_iata, dest_iata = legs[0], legs[-1]
        if ac_lat is None or ac_lon is None:
            return None
        origin_raw, dest_raw = await asyncio.gather(
            _fetch_hexdb_airport(client, origin_iata), _fetch_hexdb_airport(client, dest_iata)
        )
        if not origin_raw or not dest_raw:
            return None
        if not is_route_plausible(
            ac_lat, ac_lon, origin_raw["latitude"], origin_raw["longitude"], dest_raw["latitude"], dest_raw["longitude"]
        ):
            return None
        return {"origin": _airport_summary(origin_raw), "destination": _airport_summary(dest_raw)}
    except Exception as exc:
        err_msg = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
        logger.debug("hexdb.io route lookup failed for %s: %s", callsign, err_msg)
        return None


async def _fetch_single_photo(
    client: httpx.AsyncClient,
    registration: str | None,
    hex_code: str | None,
) -> dict[str, Any]:
    # 1. Try Planespotters by registration
    if registration:
        try:
            url = PLANESPOTTERS_URL.format(reg=registration)
            async with _PLANESPOTTERS_SEMAPHORE:
                resp = await client.get(url, headers=_PLANESPOTTERS_HEADERS, timeout=_SINGLE_REQUEST_TIMEOUT)
            if resp.status_code == 200:
                data = resp.json()
                photos = data.get("photos") if isinstance(data, dict) else []
                if photos and isinstance(photos, list) and isinstance(photos[0], dict):
                    first = photos[0]
                    thumb_large = first.get("thumbnail_large")
                    thumb_std = first.get("thumbnail")
                    thumb = (thumb_large.get("src") if isinstance(thumb_large, dict) else None) or (
                        thumb_std.get("src") if isinstance(thumb_std, dict) else None
                    )
                    if thumb:
                        return {
                            "photo_thumbnail_url": thumb,
                            "photo_url": first.get("link"),
                            "photo_photographer": first.get("photographer"),
                            "photo_link": first.get("link"),
                        }
        except Exception as exc:
            err_msg = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
            logger.debug("Planespotters lookup failed for %s: %s", registration, err_msg)

    # 2. Try ADSBDB aircraft endpoint by hex
    if hex_code:
        try:
            url = ADSBDB_AIRCRAFT_URL.format(hex=hex_code)
            async with _ADSBDB_SEMAPHORE:
                resp = await client.get(url, headers=_HEADERS, timeout=_SINGLE_REQUEST_TIMEOUT)
            if resp.status_code == 200:
                data = resp.json()
                ac_data = data.get("response", {}).get("aircraft", {}) if isinstance(data, dict) else {}
                if isinstance(ac_data, dict):
                    thumb = ac_data.get("url_photo_thumbnail") or ac_data.get("url_photo")
                    if thumb:
                        return {
                            "photo_thumbnail_url": thumb,
                            "photo_url": ac_data.get("url_photo") or thumb,
                            "photo_photographer": None,
                            "photo_link": None,
                        }
        except Exception as exc:
            err_msg = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
            logger.debug("ADSBDB photo lookup failed for %s: %s", hex_code, err_msg)

    return {
        "photo_thumbnail_url": None,
        "photo_url": None,
        "photo_photographer": None,
        "photo_link": None,
    }


async def _fetch_routes(client: httpx.AsyncClient, flights: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Look up origin/destination for `flights`, keyed by callsign.

    Uses ADSBDB as primary route source with fallback to adsb.lol routeset.
    Cached per-callsign in the shared process-wide `cache` singleton.
    """
    routes: dict[str, dict[str, Any]] = {}
    to_fetch: list[dict[str, Any]] = []
    seen: set[str] = set()
    for flight in flights:
        callsign = flight["callsign"]
        if not callsign or callsign in seen:
            continue
        seen.add(callsign)
        cached = cache.get(_route_cache_key(callsign))
        if cached is not None:
            routes[callsign] = cached
        elif flight["latitude"] is not None and flight["longitude"] is not None:
            if len(to_fetch) < _MAX_UNCACHED_ENRICHMENTS:
                to_fetch.append({"callsign": callsign, "lat": flight["latitude"], "lng": flight["longitude"]})

    if not to_fetch:
        return routes

    # 1. Query ADSBDB concurrently for all uncached callsigns
    adsbdb_tasks = [
        _fetch_single_adsbdb_route(client, plane["callsign"], plane["lat"], plane["lng"]) for plane in to_fetch
    ]
    adsbdb_results = await asyncio.gather(*adsbdb_tasks, return_exceptions=True)

    unresolved_planes: list[dict[str, Any]] = []
    for plane, result in zip(to_fetch, adsbdb_results, strict=False):
        callsign = plane["callsign"]
        if isinstance(result, dict) and result.get("origin") and result.get("destination"):
            routes[callsign] = result
            cache.set(_route_cache_key(callsign), result, _ROUTE_CACHE_TTL_FOUND_SECONDS)
        else:
            unresolved_planes.append(plane)

    if not unresolved_planes:
        return routes

    # 2. Fallback to adsb.lol routeset for remaining unresolved planes
    results = []
    try:
        if _backoff_remaining() > 0:
            raise FlightFeedBackoffError(_backoff_remaining())
        # Routes are a nice-to-have: only spend a request on them when the
        # budget still has one left over for the next position update.
        if not _take_request_token(keep=1):
            logger.debug("Skipping adsb.lol routeset: request budget is low")
            return routes
        response = await client.post(ROUTESET_URL, json={"planes": unresolved_planes}, timeout=_SINGLE_REQUEST_TIMEOUT)
        _note_rate_limit_headers(response)
        if response.status_code == 429:
            # Same host and limit as the point feed: back off both together.
            _start_backoff(response)
        response.raise_for_status()
        data = response.json()
        results = data if isinstance(data, list) else []
    except Exception as exc:
        err_msg = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
        logger.warning("Could not fetch flight routes from adsb.lol: %s", err_msg)
        results = []

    planes_by_callsign = {plane["callsign"]: plane for plane in unresolved_planes}
    resolved: set[str] = set()
    for result in results:
        if not isinstance(result, dict):
            continue
        callsign = (result.get("callsign") or "").strip()
        if not callsign:
            continue
        plane = planes_by_callsign.get(callsign)
        route = _parse_route(result, plane["lat"] if plane else None, plane["lng"] if plane else None)
        routes[callsign] = route
        resolved.add(callsign)
        ttl = _ROUTE_CACHE_TTL_FOUND_SECONDS if route["origin"] else _ROUTE_CACHE_TTL_NOT_FOUND_SECONDS
        cache.set(_route_cache_key(callsign), route, ttl)

    # 3. Fallback to hexdb.io for whatever's still unresolved after both
    # ADSBDB and adsb.lol's routeset
    still_unresolved = [plane for plane in unresolved_planes if plane["callsign"] not in resolved]
    if still_unresolved:
        hexdb_tasks = [
            _fetch_single_hexdb_route(client, plane["callsign"], plane["lat"], plane["lng"])
            for plane in still_unresolved
        ]
        hexdb_results = await asyncio.gather(*hexdb_tasks, return_exceptions=True)
        for plane, result in zip(still_unresolved, hexdb_results, strict=False):
            if isinstance(result, dict) and result.get("origin") and result.get("destination"):
                callsign = plane["callsign"]
                routes[callsign] = result
                resolved.add(callsign)
                cache.set(_route_cache_key(callsign), result, _ROUTE_CACHE_TTL_FOUND_SECONDS)

    for plane in unresolved_planes:
        callsign = plane["callsign"]
        if callsign not in resolved:
            no_route = {"origin": None, "destination": None}
            routes[callsign] = no_route
            cache.set(_route_cache_key(callsign), no_route, _ROUTE_CACHE_TTL_NOT_FOUND_SECONDS)

    return routes


async def _fetch_photos(client: httpx.AsyncClient, flights: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Look up aircraft photos, keyed by registration or hex code."""
    photos: dict[str, dict[str, Any]] = {}
    to_fetch: list[dict[str, Any]] = []
    seen: set[str] = set()

    for flight in flights:
        key = flight.get("registration") or flight.get("hex")
        if not key or key in seen:
            continue
        seen.add(key)
        cached = cache.get(_photo_cache_key(key))
        if cached is not None:
            photos[key] = cached
        elif len(to_fetch) < _MAX_UNCACHED_ENRICHMENTS:
            to_fetch.append({"key": key, "registration": flight.get("registration"), "hex": flight.get("hex")})

    if not to_fetch:
        return photos

    tasks = [_fetch_single_photo(client, item["registration"], item["hex"]) for item in to_fetch]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    for item, result in zip(to_fetch, results, strict=False):
        key = item["key"]
        if isinstance(result, dict) and result.get("photo_thumbnail_url"):
            photos[key] = result
            cache.set(_photo_cache_key(key), result, _PHOTO_CACHE_TTL_FOUND_SECONDS)
        else:
            no_photo = {
                "photo_thumbnail_url": None,
                "photo_url": None,
                "photo_photographer": None,
                "photo_link": None,
            }
            photos[key] = no_photo
            cache.set(_photo_cache_key(key), no_photo, _PHOTO_CACHE_TTL_NOT_FOUND_SECONDS)

    return photos


class FlightsPlugin(Plugin):
    id = "flights"
    name = "Flights"
    # Aircraft move fast (a jet covers ~7nm/minute) so this needs to refresh
    # much more often than weather's 600s to feel "live".
    refresh_interval_seconds = 120
    # Each household member cares about aircraft near their own location,
    # not a shared one — see Plugin.settings_scope.
    settings_scope = "personal"
    # A flight list needs more room than a single grid cell to be readable.
    default_layout: ClassVar[dict[str, int]] = {"colSpan": 2, "rowSpan": 1}
    # Same Fort Worth, TX default as the weather plugin, swapped out by the
    # user via the detail view's location search.
    default_settings: ClassVar[dict[str, Any]] = {
        "latitude": 32.7555,
        "longitude": -97.3308,
        "location_name": "Fort Worth, TX",
        "radius_nm": 15,
        "speed_unit": "mph",
    }

    def _location(self) -> tuple[Any, Any, Any]:
        settings = self.config["settings"]
        lat = settings.get("latitude", self.default_settings.get("latitude", 32.7555))
        lon = settings.get("longitude", self.default_settings.get("longitude", -97.3308))
        radius = settings.get("radius_nm", self.default_settings.get("radius_nm", 15))
        return lat, lon, radius

    async def _fetch(self, client: httpx.AsyncClient) -> list[dict[str, Any]]:
        lat, lon, radius = self._location()
        url = ADSB_URL.format(lat=lat, lon=lon, radius_nm=radius)
        remaining = _backoff_remaining()
        if remaining > 0:
            raise FlightFeedBackoffError(remaining)
        if not _take_request_token():
            raise FlightFeedBudgetError(_seconds_until_token())
        try:
            response = await client.get(url)
            if response.status_code == 429 or response.status_code >= 500:
                _note_rate_limit_headers(response)
                delay = _start_backoff(response)
                logger.warning(
                    "adsb.lol returned HTTP %s for widget '%s'; backing off for %.0fs",
                    response.status_code,
                    self.id,
                    delay,
                )
            response.raise_for_status()
            _clear_backoff()
            _note_rate_limit_headers(response)
            data = response.json()
            if isinstance(data, dict):
                ac = data.get("ac")
                return ac if isinstance(ac, list) else []
            return []
        except Exception as exc:
            err_msg = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
            logger.warning("Could not fetch nearby flights from ADS-B feed for widget '%s': %s", self.id, err_msg)
            raise

    async def _nearby_flights(self) -> dict[str, Any]:
        """Fetch, normalize, and enrich nearby flights.

        Returns {"flights": [...], "stale": bool, "fetched_at": iso str | None}.
        On a fetch failure this falls back to the last successful result
        (if still within _LAST_GOOD_CACHE_TTL_SECONDS) with stale=True
        instead of raising, so a transient ADS-B feed outage degrades the
        tile rather than 500ing it -- same stale-data contract as
        nasa_apod/artificial_analysis, see _LAST_GOOD_CACHE_TTL_SECONDS for
        why the fallback itself lives in the in-memory cache here instead of
        their SQLite-backed equivalent.
        """
        fresh_key = _fresh_cache_key(*self._location())
        fresh = cache.get(fresh_key)
        if fresh is not None:
            return fresh
        # Serialise fetches per location so a summary and detail request
        # arriving together share one upstream call instead of racing.
        lock = _fetch_locks.setdefault(fresh_key, asyncio.Lock())
        async with lock:
            fresh = cache.get(fresh_key)
            if fresh is not None:
                return fresh
            result = await self._fetch_nearby_flights()
            if not result.get("error"):
                cache.set(fresh_key, result, _FRESH_CACHE_TTL_SECONDS)
            return result

    async def _fetch_nearby_flights(self) -> dict[str, Any]:
        cache_key = _last_good_cache_key(self.id, self.requesting_user_id)
        headers = dict(_HEADERS)
        api_key = (await effective_settings()).get("adsb_lol_api_key")
        if api_key:
            headers["x-api-key"] = api_key
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=3.0), headers=headers) as client:
            try:
                aircraft = await self._fetch(client)
            except Exception as exc:
                last_good = cache.get(cache_key)
                if isinstance(exc, FlightFeedBudgetError) and last_good is not None:
                    # Our own pacing, not a failure: the last positions are
                    # at most a few minutes old, so show them without alarm.
                    age = time.time() - last_good.get("fetched_ts", 0)
                    return {
                        "flights": last_good["flights"],
                        "stale": age > _STALE_AFTER_SECONDS,
                        "fetched_at": last_good["fetched_at"],
                    }
                errors = _feed_error_fields(exc)
                if last_good is not None:
                    return {
                        "flights": last_good["flights"],
                        "stale": True,
                        "fetched_at": last_good["fetched_at"],
                        **errors,
                    }
                return {"flights": [], "stale": False, "fetched_at": None, **errors}

            flights = [_normalize(ac) for ac in aircraft if isinstance(ac, dict) and ac.get("alt_baro") != "ground"]
            flights.sort(key=lambda f: f["distance_nm"] if f["distance_nm"] is not None else float("inf"))
            # Never fetch routes or photos for aircraft beyond what either endpoint
            # ever displays, bounding the batch size even when radius_nm is large.
            target_slice = flights[:_FLIGHT_CAP]
            try:
                routes, photos = await asyncio.wait_for(
                    asyncio.gather(
                        _fetch_routes(client, target_slice),
                        _fetch_photos(client, target_slice),
                    ),
                    timeout=_ENRICHMENT_TIMEOUT_SECONDS,
                )
            except TimeoutError:
                logger.warning("Flight routes and photos lookup timed out after %.1fs", _ENRICHMENT_TIMEOUT_SECONDS)
                routes, photos = {}, {}
            except Exception as exc:
                err_msg = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
                logger.warning("Flight enrichment failed: %s", err_msg)
                routes, photos = {}, {}

        for flight in flights:
            route = routes.get(flight["callsign"])
            if route is not None:
                flight["origin"], flight["destination"] = route["origin"], route["destination"]
            photo_key = flight.get("registration") or flight.get("hex")
            photo = photos.get(photo_key) if photo_key else None
            if photo is not None:
                flight["photo_thumbnail_url"] = photo.get("photo_thumbnail_url")
                flight["photo_url"] = photo.get("photo_url")
                flight["photo_photographer"] = photo.get("photo_photographer")
                flight["photo_link"] = photo.get("photo_link")

        fetched_at = datetime.now(UTC).isoformat()
        cache.set(
            cache_key,
            {"flights": flights, "fetched_at": fetched_at, "fetched_ts": time.time()},
            _LAST_GOOD_CACHE_TTL_SECONDS,
        )
        return {"flights": flights, "stale": False, "fetched_at": fetched_at}

    async def get_summary(self) -> dict[str, Any]:
        settings = self.config["settings"]
        result = await self._nearby_flights()
        flights = result["flights"]
        return {
            "location_name": settings.get("location_name") or t("flights.your_location", self.locale),
            "radius_nm": settings.get("radius_nm", self.default_settings.get("radius_nm", 15)),
            "count": len(flights),
            "flights": flights[:_FLIGHT_CAP],
            "truncated": len(flights) > _FLIGHT_CAP,
            "stale": result["stale"],
            "fetched_at": result["fetched_at"],
            **{k: result[k] for k in ("error", "error_code", "error_detail") if k in result},
        }

    async def get_detail(self) -> dict[str, Any]:
        settings = self.config["settings"]
        result = await self._nearby_flights()
        flights = result["flights"]
        return {
            "location_name": settings.get("location_name") or t("flights.your_location", self.locale),
            "latitude": settings.get("latitude", self.default_settings["latitude"]),
            "longitude": settings.get("longitude", self.default_settings["longitude"]),
            "radius_nm": settings.get("radius_nm", self.default_settings.get("radius_nm", 15)),
            "speed_unit": settings.get("speed_unit", "mph"),
            "count": len(flights),
            "flights": flights[:_FLIGHT_CAP],
            "truncated": len(flights) > _FLIGHT_CAP,
            "stale": result["stale"],
            "fetched_at": result["fetched_at"],
            **{k: result[k] for k in ("error", "error_code", "error_detail") if k in result},
        }

    def get_ai_tools(self) -> list[ToolDef]:
        async def get_nearby_flights_summary() -> dict[str, Any]:
            return await self.get_summary()

        tool_name = (
            "get_nearby_flights_summary"
            if self.id == "flights"
            else f"get_nearby_flights_summary_{self.id.replace('-', '_')}"
        )
        location_name = self.config["settings"].get("location_name")
        desc = (
            f"Get a summary of aircraft currently near {location_name}."
            if location_name
            else "Get a summary of aircraft currently near the dashboard's configured location."
        )
        return [
            ToolDef(
                name=tool_name,
                description=desc,
                parameters={"type": "object", "properties": {}},
                handler=get_nearby_flights_summary,
            )
        ]
