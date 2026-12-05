"""Connection checks for the global (Admin → Settings) integrations.

Each check takes the effective app settings (stored values with any unsaved
form values layered on top) and either returns a short human-readable
detail ("12 models available") or raises :class:`ConnectionCheckError` with
a message that says *why* it failed: unreachable, key rejected, bad URL.

Every check uses the cheapest authenticated call the service offers, so a
Test click never spends tokens or quota worth mentioning.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from app.integrations import artificial_analysis_client, caldav_client, nasa_open_api_client, searxng_client

_TIMEOUT_SECONDS = 10


class ConnectionCheckError(Exception):
    """A connection check failed; `message` is shown to the admin as-is.

    Messages are written here, never copied from a lower-level exception:
    httpx errors can carry the request URL, and some services (TMDB) take
    the API key as a query parameter.
    """

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _require(settings: dict[str, Any], key: str, label: str) -> str:
    value = str(settings.get(key) or "").strip()
    if not value:
        raise ConnectionCheckError(f"{label} is not set")
    return value


async def _get_json(
    service: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
) -> Any:
    async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
        try:
            response = await client.get(url, headers=headers, params=params)
        except httpx.HTTPError as exc:
            raise ConnectionCheckError(f"Could not reach {service} ({exc.__class__.__name__})") from exc
    if response.status_code in (401, 403):
        raise ConnectionCheckError(f"{service} rejected the credentials (HTTP {response.status_code})")
    if response.status_code == 429:
        raise ConnectionCheckError(f"{service} is rate limiting requests (HTTP 429); try again later")
    if response.status_code >= 400:
        raise ConnectionCheckError(f"{service} returned HTTP {response.status_code}: {response.text[:200]}")
    try:
        return response.json()
    except ValueError as exc:
        raise ConnectionCheckError(f"{service} returned a non-JSON response (HTTP {response.status_code})") from exc


def _model_count(body: Any, key: str) -> int:
    items = body.get(key) if isinstance(body, dict) else None
    return len(items) if isinstance(items, list) else 0


async def check_anthropic(settings: dict[str, Any]) -> str:
    key = _require(settings, "anthropic_api_key", "Anthropic API key")
    body = await _get_json(
        "Anthropic",
        "https://api.anthropic.com/v1/models",
        headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
    )
    return f"Key accepted ({_model_count(body, 'data')} models available)"


async def check_openai(settings: dict[str, Any]) -> str:
    key = _require(settings, "openai_api_key", "OpenAI API key")
    body = await _get_json("OpenAI", "https://api.openai.com/v1/models", headers={"Authorization": f"Bearer {key}"})
    return f"Key accepted ({_model_count(body, 'data')} models available)"


async def check_gemini(settings: dict[str, Any]) -> str:
    key = _require(settings, "gemini_api_key", "Gemini API key")
    body = await _get_json(
        "Google Gemini",
        "https://generativelanguage.googleapis.com/v1beta/models",
        headers={"x-goog-api-key": key},
    )
    return f"Key accepted ({_model_count(body, 'models')} models available)"


async def check_searxng(settings: dict[str, Any]) -> str:
    url = _require(settings, "searxng_url", "SearXNG URL")
    try:
        results = await searxng_client.search("tilora", url, limit=3)
    except searxng_client.SearXNGError as exc:
        raise ConnectionCheckError(str(exc)) from exc
    return f"Search works ({len(results)} results for a test query)"


async def check_piper(settings: dict[str, Any]) -> str:
    # Piper servers don't share a standard health endpoint (see
    # piper_client's note), so this checks that the server answers at all.
    url = _require(settings, "piper_server_url", "Piper server URL")
    if not url.startswith(("http://", "https://")):
        raise ConnectionCheckError("Piper server URL must start with http:// or https://")
    async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
        try:
            response = await client.get(url)
        except httpx.HTTPError as exc:
            raise ConnectionCheckError(f"Could not reach Piper at {url} ({exc.__class__.__name__})") from exc
    if response.status_code >= 500:
        raise ConnectionCheckError(f"Piper server returned HTTP {response.status_code}")
    return f"Piper server is reachable (HTTP {response.status_code})"


async def check_caldav(settings: dict[str, Any]) -> str:
    url = _require(settings, "caldav_url", "CalDAV URL")
    username = _require(settings, "caldav_username", "CalDAV username")
    password = _require(settings, "caldav_password", "CalDAV password")
    try:
        calendars = await caldav_client.list_calendars(url, username, password)
    except caldav_client.CalDAVAuthError as exc:
        raise ConnectionCheckError("CalDAV server rejected the username or password") from exc
    except Exception as exc:  # caldav raises a mix of its own and requests/lxml errors
        raise ConnectionCheckError(f"CalDAV check failed ({exc.__class__.__name__})") from exc
    return f"Signed in ({len(calendars)} calendars found)"


async def check_discord(settings: dict[str, Any]) -> str:
    token = _require(settings, "discord_bot_token", "Discord bot token")
    body = await _get_json(
        "Discord", "https://discord.com/api/v10/users/@me", headers={"Authorization": f"Bot {token}"}
    )
    name = body.get("username") if isinstance(body, dict) else None
    return f"Signed in as {name}" if name else "Token accepted"


async def check_tmdb(settings: dict[str, Any]) -> str:
    key = _require(settings, "tmdb_api_key", "TMDB API key")
    await _get_json("TMDB", "https://api.themoviedb.org/3/configuration", params={"api_key": key})
    return "Key accepted"


async def check_artificial_analysis(settings: dict[str, Any]) -> str:
    key = _require(settings, "artificial_analysis_api_key", "Artificial Analysis API key")
    try:
        count = await artificial_analysis_client.check_api_key(key)
    except artificial_analysis_client.ArtificialAnalysisError as exc:
        raise ConnectionCheckError(str(exc)) from exc
    return f"Key accepted ({count} models on the first page)"


async def check_nasa(settings: dict[str, Any]) -> str:
    key = _require(settings, "nasa_api_key", "NASA API key")
    try:
        count = await nasa_open_api_client.check_api_key(key)
    except nasa_open_api_client.NASAApiError as exc:
        raise ConnectionCheckError(str(exc)) from exc
    return f"Key accepted ({count:,} near-Earth asteroids tracked)"


async def check_adsb_lol(settings: dict[str, Any]) -> str:
    key = _require(settings, "adsb_lol_api_key", "adsb.lol API key")
    async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
        try:
            # A 1 nm circle: the smallest request the API takes. It counts
            # as one request against the key's daily limit.
            response = await client.get("https://api.adsb.lol/v2/point/0/0/1", headers={"x-api-key": key})
        except httpx.HTTPError as exc:
            raise ConnectionCheckError(f"Could not reach adsb.lol ({exc.__class__.__name__})") from exc
    if response.status_code in (401, 403):
        raise ConnectionCheckError(f"adsb.lol rejected the API key (HTTP {response.status_code})")
    if response.status_code == 429:
        raise ConnectionCheckError("adsb.lol says today's request limit is used up (HTTP 429)")
    if response.status_code >= 400:
        raise ConnectionCheckError(f"adsb.lol returned HTTP {response.status_code}")
    limit = response.headers.get("x-ratelimit-limit", "").split(",")[0].strip()
    remaining = response.headers.get("x-ratelimit-remaining")
    if limit and remaining:
        return f"Key accepted ({remaining} of {limit} requests left today)"
    return "Key accepted"


CHECKS: dict[str, Callable[[dict[str, Any]], Awaitable[str]]] = {
    "anthropic": check_anthropic,
    "openai": check_openai,
    "gemini": check_gemini,
    "searxng": check_searxng,
    "piper": check_piper,
    "caldav": check_caldav,
    "discord": check_discord,
    "tmdb": check_tmdb,
    "artificial_analysis": check_artificial_analysis,
    "nasa": check_nasa,
    "adsb_lol": check_adsb_lol,
}
