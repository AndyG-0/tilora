from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, field_validator

from app.auth import get_current_admin
from app.config import APP_SETTINGS_KEYS, EFFECTIVE_SETTINGS_CACHE_KEY, SECRET_APP_SETTINGS_KEYS, effective_settings
from app.integrations import settings_checks
from app.storage.cache import cache
from app.storage.db import save_app_settings

router = APIRouter(prefix="/api/settings", tags=["settings"], dependencies=[Depends(get_current_admin)])

_SECRET_KEYS = SECRET_APP_SETTINGS_KEYS
# Not secret, but user-editable app settings that aren't ai_model/timezone —
# returned as-is (unlike _SECRET_KEYS, which only expose a `has_<key>` flag)
# so the user can see/edit them without retyping.
_PLAIN_KEYS = (
    "ai_reasoning_effort",
    "ai_agent_name",
    "searxng_url",
    "caldav_url",
    "caldav_username",
    "openai_tts_enabled",
    "openai_tts_model",
    "openai_stt_enabled",
    "openai_stt_model",
    "piper_tts_enabled",
    "piper_server_url",
    "piper_voices",
)
# Widgets whose summary/detail is derived entirely from global app settings
# (not their own per-widget settings) — their cache must be invalidated
# whenever those settings change, or they'd keep serving a stale value for
# up to `refresh_interval_seconds`.
_GLOBAL_SETTINGS_WIDGET_IDS = ("clock", "date")


class UpdateSettingsRequest(BaseModel):
    # `extra="forbid"` doubles as the allow-list: a key outside APP_SETTINGS_KEYS
    # is rejected with a 422 instead of being silently persisted.
    model_config = ConfigDict(extra="forbid")

    ai_model: str | None = None
    ai_reasoning_effort: str | None = None
    ai_agent_name: str | None = None
    searxng_url: str | None = None
    timezone: str | None = None
    anthropic_api_key: str | None = None
    openai_api_key: str | None = None
    gemini_api_key: str | None = None
    openai_tts_enabled: str | None = None
    openai_tts_model: str | None = None
    openai_stt_enabled: str | None = None
    openai_stt_model: str | None = None
    piper_tts_enabled: str | None = None
    piper_server_url: str | None = None
    piper_voices: str | None = None
    tmdb_api_key: str | None = None
    artificial_analysis_api_key: str | None = None
    nasa_api_key: str | None = None
    adsb_lol_api_key: str | None = None
    discord_bot_token: str | None = None
    google_calendar_client_id: str | None = None
    google_calendar_client_secret: str | None = None
    microsoft_calendar_client_id: str | None = None
    microsoft_calendar_client_secret: str | None = None
    caldav_url: str | None = None
    caldav_username: str | None = None
    caldav_password: str | None = None

    @field_validator("searxng_url")
    @classmethod
    def validate_searxng_url(cls, v: str | None) -> str | None:
        if v is None:
            return None
        stripped = v.strip()
        if not stripped:
            return ""
        if not (stripped.startswith("http://") or stripped.startswith("https://")):
            raise ValueError("SearXNG URL must start with http:// or https://")
        return stripped


assert set(UpdateSettingsRequest.model_fields) == set(APP_SETTINGS_KEYS), (
    "UpdateSettingsRequest fields must mirror APP_SETTINGS_KEYS exactly"
)


def _public_shape(current: dict[str, Any]) -> dict[str, Any]:
    # Secrets are write-only: callers get a boolean "is it set", never the
    # raw value, so the key can't leak back out over the API.
    return {
        "ai_model": current["ai_model"],
        "timezone": current["timezone"],
        **{key: current.get(key) or "" for key in _PLAIN_KEYS},
        **{f"has_{key}": bool(current.get(key)) for key in _SECRET_KEYS},
    }


@router.get("")
async def get_settings():
    return _public_shape(await effective_settings())


@router.patch("")
async def update_settings(payload: UpdateSettingsRequest):
    # An empty string means "clear this key"; `save_app_settings` deletes
    # the override for any key mapped to None, falling back to the .env
    # default (or unset) on the next read. `exclude_unset` keeps this a
    # partial update — a key the client never sent stays untouched.
    overrides = {key: (value if value != "" else None) for key, value in payload.model_dump(exclude_unset=True).items()}
    await asyncio.to_thread(save_app_settings, overrides)
    cache.delete(EFFECTIVE_SETTINGS_CACHE_KEY)
    for widget_id in _GLOBAL_SETTINGS_WIDGET_IDS:
        cache.delete_prefix(f"summary:{widget_id}:")
        cache.delete_prefix(f"detail:{widget_id}:")
    if "tmdb_api_key" in overrides:
        cache.delete_prefix("summary:movies")
        cache.delete_prefix("detail:movies")
        cache.delete_prefix("movies:providers:")
    if "artificial_analysis_api_key" in overrides:
        cache.delete_prefix("summary:artificial_analysis")
        cache.delete_prefix("detail:artificial_analysis")
    if "nasa_api_key" in overrides:
        for prefix in ("summary:space_watch", "detail:space_watch", "summary:epic_earth", "detail:epic_earth"):
            cache.delete_prefix(prefix)
        cache.delete_prefix("nasa_open_api:")
    if "adsb_lol_api_key" in overrides:
        # The request budget was sized for the old key's limit.
        cache.delete_prefix("flights:budget")
        cache.delete_prefix("flights:backoff")
    if "discord_bot_token" in overrides:
        cache.delete_prefix("summary:discord")
        cache.delete_prefix("detail:discord")
    return _public_shape(await effective_settings())


@router.post("/{service}/test-connection")
async def test_settings_connection(service: str, payload: dict[str, Any]):
    """Check a global integration with the form's values, without saving them.

    Blank fields fall back to the stored value, so an admin can test a saved
    secret without retyping it. Always answers 200 with ``{ok, detail,
    error}`` (same shape as the network-settings test endpoints) so the UI
    can show the reason inline.
    """
    check = settings_checks.CHECKS.get(service)
    if check is None:
        raise HTTPException(status_code=404, detail=f"No connection test for '{service}'")
    overrides = {
        key: value
        for key, value in payload.items()
        if key in APP_SETTINGS_KEYS and value is not None and not (isinstance(value, str) and not value.strip())
    }
    candidate = {**(await effective_settings()), **overrides}
    try:
        detail = await check(candidate)
    except settings_checks.ConnectionCheckError as exc:
        return {"ok": False, "detail": None, "error": exc.message}
    return {"ok": True, "detail": detail, "error": None}
