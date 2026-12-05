"""NASA Open APIs client: NeoWs (near-Earth asteroids), DONKI (space weather)
and EPIC (whole-Earth photos).

NeoWs and DONKI live on api.nasa.gov and need the household's NASA key
(`nasa_api_key`). A key allows about 1,000 requests an hour, shared by every
tile that uses it, so each call is cached (asteroids for hours, space weather
for an hour) and a 429 pauses *all* api.nasa.gov calls until NASA's limit
resets, rather than letting each tile keep knocking.

EPIC is read from epic.gsfc.nasa.gov, NASA's own keyless copy of the same
API, so the Earth tile works without a key and never spends the key's
hourly allowance.

The key is sent as a query parameter (NASA's only option), so neither it nor
a request URL ever goes into an error message or a log line.
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, date, datetime
from typing import Any

import httpx

from app.plugins.health import code_for_status
from app.storage.cache import cache, cached_call

logger = logging.getLogger(__name__)

API_BASE = "https://api.nasa.gov"
EPIC_API_BASE = "https://epic.gsfc.nasa.gov/api"
EPIC_ARCHIVE_BASE = "https://epic.gsfc.nasa.gov/archive"

EPIC_COLLECTIONS = ("natural", "enhanced")
DONKI_KINDS = ("FLR", "CME", "GST", "notifications")

# NeoWs refuses feed windows longer than seven days.
NEO_FEED_MAX_DAYS = 7

_TIMEOUT_SECONDS = 20
_NEO_TTL_SECONDS = 6 * 3600
_DONKI_TTL_SECONDS = 3600
_EPIC_TTL_SECONDS = 3 * 3600

BACKOFF_KEY = "nasa_open_api:backoff"
# NASA's limit is a rolling hour; when it doesn't say how long to wait, a
# quarter hour lets most of the window roll off without going dark for long.
_DEFAULT_RATE_LIMIT_PAUSE_SECONDS = 15 * 60
_MAX_PAUSE_SECONDS = 3600


class NASAApiError(Exception):
    """An api.nasa.gov or EPIC call that gave no usable answer.

    `code` is one of the shared summary error codes (see app.plugins.health);
    `retry_after` is how many seconds to wait, when known.
    """

    def __init__(self, message: str, code: str = "upstream_error", retry_after: float | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.retry_after = retry_after


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("Retry-After")
    try:
        return float(value) if value else None
    except ValueError:
        return None


def _check_backoff() -> None:
    backoff = cache.get(BACKOFF_KEY)
    if backoff is None:
        return
    remaining = backoff["until"] - time.time()
    if remaining > 0:
        raise NASAApiError("NASA's API is rate limiting this key", "rate_limited", remaining)


def _start_backoff(retry_after: float | None) -> float:
    pause = max(1.0, min(float(retry_after or _DEFAULT_RATE_LIMIT_PAUSE_SECONDS), _MAX_PAUSE_SECONDS))
    cache.set(BACKOFF_KEY, {"until": time.time() + pause}, int(pause) + 1)
    return pause


async def _get_json(service: str, url: str, params: dict[str, Any], *, keyed: bool) -> Any:
    """GET a NASA endpoint. `keyed` calls share the api.nasa.gov backoff."""
    if keyed:
        _check_backoff()
    async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
        try:
            response = await client.get(url, params=params)
        except httpx.HTTPError as exc:
            # str(exc) can include the URL, and with it the key.
            raise NASAApiError(f"Could not reach {service} ({exc.__class__.__name__})", "unreachable") from None
    if response.status_code == 429:
        pause = _start_backoff(_retry_after(response)) if keyed else _retry_after(response)
        raise NASAApiError(f"{service} is rate limiting requests (HTTP 429)", "rate_limited", pause)
    if response.status_code in (401, 403):
        raise NASAApiError(f"{service} rejected the API key (HTTP {response.status_code})", "auth")
    if response.status_code >= 400:
        raise NASAApiError(f"{service} returned HTTP {response.status_code}", code_for_status(response.status_code))
    if not response.content.strip():
        return None
    try:
        return response.json()
    except ValueError:
        raise NASAApiError(f"{service} sent a response that isn't JSON", "upstream_error") from None


def _float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# --- NeoWs --------------------------------------------------------------------


def _approach(neo: dict[str, Any]) -> dict[str, Any] | None:
    """One asteroid's Earth close approach in the feed window, flattened."""
    earth = [a for a in neo.get("close_approach_data") or [] if a.get("orbiting_body", "Earth") == "Earth"]
    if not earth:
        return None
    approach = earth[0]
    epoch_ms = approach.get("epoch_date_close_approach")
    at = datetime.fromtimestamp(epoch_ms / 1000, UTC).isoformat().replace("+00:00", "Z") if epoch_ms else None
    meters = (neo.get("estimated_diameter") or {}).get("meters") or {}
    miss = approach.get("miss_distance") or {}
    return {
        "id": str(neo.get("id", "")),
        "name": str(neo.get("name", "")).strip(),
        "close_approach_at": at,
        "miss_lunar": _float(miss.get("lunar")),
        "miss_km": _float(miss.get("kilometers")),
        "velocity_kps": _float((approach.get("relative_velocity") or {}).get("kilometers_per_second")),
        "diameter_m_min": _float(meters.get("estimated_diameter_min")),
        "diameter_m_max": _float(meters.get("estimated_diameter_max")),
        "hazardous": bool(neo.get("is_potentially_hazardous_asteroid")),
        "jpl_url": neo.get("nasa_jpl_url"),
    }


def parse_neo_feed(body: Any) -> list[dict[str, Any]]:
    """NeoWs feed → close approaches, nearest first."""
    if not isinstance(body, dict):
        raise NASAApiError("NASA's asteroid feed sent an unexpected response", "upstream_error")
    approaches = [
        parsed
        for day in (body.get("near_earth_objects") or {}).values()
        for neo in day or []
        if (parsed := _approach(neo)) is not None and parsed["miss_lunar"] is not None
    ]
    return sorted(approaches, key=lambda a: a["miss_lunar"])


async def get_neo_feed(api_key: str, start: date, end: date) -> list[dict[str, Any]]:
    """Asteroids passing Earth between `start` and `end` (at most seven days)."""
    if (end - start).days >= NEO_FEED_MAX_DAYS:
        raise ValueError("NeoWs feed windows are limited to seven days")

    async def fetch() -> list[dict[str, Any]]:
        body = await _get_json(
            "NASA's asteroid feed",
            f"{API_BASE}/neo/rest/v1/feed",
            {"start_date": start.isoformat(), "end_date": end.isoformat(), "api_key": api_key},
            keyed=True,
        )
        return parse_neo_feed(body)

    return await cached_call(f"nasa_open_api:neo:{start}:{end}", _NEO_TTL_SECONDS, fetch)


# --- DONKI --------------------------------------------------------------------


async def get_donki(api_key: str, kind: str, start: date, end: date) -> list[dict[str, Any]]:
    """Raw DONKI events of `kind` (FLR, CME, GST or notifications) in the window."""
    if kind not in DONKI_KINDS:
        raise ValueError(f"Unknown DONKI kind '{kind}'")

    async def fetch() -> list[dict[str, Any]]:
        params: dict[str, Any] = {"startDate": start.isoformat(), "endDate": end.isoformat(), "api_key": api_key}
        if kind == "notifications":
            params["type"] = "all"
        body = await _get_json("NASA's space weather service", f"{API_BASE}/DONKI/{kind}", params, keyed=True)
        # DONKI answers an empty window with an empty body or `[]`.
        if body in (None, ""):
            return []
        if not isinstance(body, list):
            raise NASAApiError("NASA's space weather service sent an unexpected response", "upstream_error")
        return [event for event in body if isinstance(event, dict)]

    return await cached_call(f"nasa_open_api:donki:{kind}:{start}:{end}", _DONKI_TTL_SECONDS, fetch)


async def check_api_key(api_key: str) -> int:
    """Cheapest keyed call there is; returns NeoWs' known-asteroid count."""
    body = await _get_json("NASA's API", f"{API_BASE}/neo/rest/v1/stats", {"api_key": api_key}, keyed=False)
    return int(body.get("near_earth_object_count", 0)) if isinstance(body, dict) else 0


# --- EPIC ---------------------------------------------------------------------


def epic_image_url(collection: str, image: str, taken_at: datetime) -> str:
    return f"{EPIC_ARCHIVE_BASE}/{collection}/{taken_at:%Y/%m/%d}/jpg/{image}.jpg"


def parse_epic(collection: str, body: Any) -> dict[str, Any]:
    """EPIC image list → the day's frames in time order, with archive URLs."""
    if not isinstance(body, list):
        raise NASAApiError("NASA's EPIC service sent an unexpected response", "upstream_error")
    frames = []
    for entry in body:
        try:
            taken_at = datetime.strptime(entry["date"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
            image = str(entry["image"])
        except (KeyError, TypeError, ValueError):
            continue
        centroid = entry.get("centroid_coordinates") or {}
        frames.append(
            {
                "identifier": str(entry.get("identifier", image)),
                "time": taken_at.isoformat().replace("+00:00", "Z"),
                "caption": entry.get("caption") or "",
                "lat": _float(centroid.get("lat")),
                "lon": _float(centroid.get("lon")),
                "image_url": epic_image_url(collection, image, taken_at),
            }
        )
    frames.sort(key=lambda f: f["time"])
    return {"date": frames[0]["time"][:10] if frames else None, "images": frames}


async def get_epic_latest(collection: str = "natural") -> dict[str, Any]:
    """The most recent day of EPIC frames for `collection`."""
    if collection not in EPIC_COLLECTIONS:
        raise ValueError(f"Unknown EPIC collection '{collection}'")

    async def fetch() -> dict[str, Any]:
        body = await _get_json("NASA's EPIC service", f"{EPIC_API_BASE}/{collection}", {}, keyed=False)
        return parse_epic(collection, body)

    return await cached_call(f"nasa_open_api:epic:{collection}", _EPIC_TTL_SECONDS, fetch)
