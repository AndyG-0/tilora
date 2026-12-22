"""Application settings and the dashboard.yaml widget config loader."""

from __future__ import annotations

import asyncio
import os
import re
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.storage.cache import cached_call

BACKEND_ROOT = Path(__file__).resolve().parent.parent
# Overridable via env for the same reason as DB_PATH below — also lets the
# Playwright e2e suite (frontend/e2e) point at an isolated fixture file
# instead of the real, gitignored dev config/dashboard.yaml.
DASHBOARD_CONFIG_PATH = Path(os.environ.get("DASHBOARD_CONFIG_PATH", str(BACKEND_ROOT / "config" / "dashboard.yaml")))
# Overridable via env so a Docker deployment can point it at a volume-mounted
# directory (mounting a named volume directly onto a single file isn't
# possible) — see docker-compose.yml.
DB_PATH = Path(os.environ.get("DB_PATH", str(BACKEND_ROOT / "storage.db")))
# Where icloudpy persists its trusted-session cookies for the private iCloud
# Photos provider, so a backend restart doesn't need a fresh 2FA prompt.
# Overridable via env for the same reason as DB_PATH (Docker volume mounts).
ICLOUD_SESSION_DIR = Path(os.environ.get("ICLOUD_SESSION_DIR", str(BACKEND_ROOT / "icloud_session")))
# Symmetric key used to encrypt secret app_settings values at rest (see
# app.crypto). Overridable via env for the same reason as DB_PATH — must
# live in the same persistent volume as the database, or a redeploy that
# loses this file would strand every encrypted secret it holds.
SECRET_KEY_PATH = Path(os.environ.get("SECRET_KEY_PATH", str(BACKEND_ROOT / "secret.key")))
# Generated closed-caption WebVTT and scrub-bar thumbnail sprites for
# completed HDHomeRun recordings, keyed by recording id (see
# app/plugins/hdhomerun/media_cache.py). Overridable via env for the same
# reason as DB_PATH — must live in the same persistent volume, or every
# redeploy pays the ffmpeg/ffprobe cost again.
HDHOMERUN_MEDIA_CACHE_DIR = Path(
    os.environ.get("HDHOMERUN_MEDIA_CACHE_DIR", str(BACKEND_ROOT / "hdhomerun_media_cache"))
)

# Local copies of NASA APOD pictures, served by app.api.nasa_apod so the tile
# keeps its last picture when NASA's API is rate limited or its links move.
NASA_APOD_IMAGE_DIR = Path(os.environ.get("NASA_APOD_IMAGE_DIR", str(BACKEND_ROOT / "nasa_apod_images")))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # AI provider config, passed straight through to litellm. Model strings
    # follow litellm's "<provider>/<model>" convention, e.g.
    # "anthropic/claude-sonnet-5", "openai/gpt-5", or "gemini/gemini-2.5-flash".
    ai_model: str = "anthropic/claude-sonnet-5"
    anthropic_api_key: str | None = None
    openai_api_key: str | None = None
    gemini_api_key: str | None = None

    # Cloud text-to-speech (OpenAI TTS), via litellm's speech passthrough
    # (litellm.aspeech). Reuses openai_api_key above rather than a dedicated
    # key — an admin enabling this almost certainly already has an OpenAI key
    # configured, and openai_tts_enabled is independent of ai_model possibly
    # being a different provider (an admin might run the assistant's brain on
    # Anthropic/Gemini but still want OpenAI's voice). Modeled as a string
    # ("" | "true"), not bool, so it round-trips through the app_settings
    # TEXT store using the same "empty string clears the override"
    # convention as every other APP_SETTINGS_KEYS field — see
    # app/api/settings.py.
    openai_tts_enabled: str = ""
    openai_tts_model: str = "gpt-4o-mini-tts"

    # Cloud speech-to-text (OpenAI Whisper), via litellm or OpenAI API.
    # Reuses openai_api_key above. Modeled as a string ("" | "true"), not bool,
    # so it round-trips through the app_settings TEXT store.
    openai_stt_enabled: str = ""
    openai_stt_model: str = "whisper-1"

    # Self-hosted Piper (https://github.com/rhasspy/piper) neural TTS. No
    # universal voice-discovery API exists across Piper server variants, so
    # rather than guessing at one, the admin lists the voice ids their server
    # has installed as a comma-separated string, each optionally followed by
    # "|Display Name" (e.g. "en_US-lessac-medium|Lessac,en_US-amy-medium") —
    # see app/tts/piper_tts.py's _parse_voices.
    piper_tts_enabled: str = ""
    piper_server_url: str | None = None
    piper_voices: str | None = None

    # Optional reasoning/thinking effort passed straight through to litellm's
    # `reasoning_effort` param ("none", "minimal", "low", "medium", "high",
    # "xhigh"). Applies across providers — litellm maps it to each one's
    # native mechanism (OpenAI o-series/gpt-5.x reasoning effort, Anthropic
    # extended thinking, Gemini thinking budgets). Unset means "don't ask for
    # a specific effort level". Some newer OpenAI reasoning models (e.g.
    # gpt-5.x) reject function-tool calls unless this is set to something —
    # see AIProvider.run_prompt.
    ai_reasoning_effort: str | None = None

    # Name the AI assistant uses to identify itself when answering questions.
    ai_agent_name: str = "Tilora"

    # URL of a self-hosted SearXNG instance (e.g. "http://searxng:8080"). When
    # configured, enables web search and fetch tools for the AI assistant.
    searxng_url: str | None = None

    @field_validator("searxng_url")
    @classmethod
    def validate_searxng_url(cls, v: str | None) -> str | None:
        if v is None:
            return None
        stripped = v.strip()
        if not stripped:
            return None
        if not (stripped.startswith("http://") or stripped.startswith("https://")):
            raise ValueError("searxng_url must start with http:// or https://")
        return stripped

    # IANA timezone (e.g. "America/Chicago"), used by any widget that
    # renders the current date/time (clock, date, ...).
    timezone: str = "UTC"

    # TMDB v3 API key, used by the movies plugin (themoviedb.org/settings/api).
    tmdb_api_key: str | None = None

    # Artificial Analysis API key, used by the artificial_analysis plugin
    # (artificialanalysis.ai/data-api) for the free-tier language-model
    # leaderboard. No demo/shared key exists — required for the widget to work.
    artificial_analysis_api_key: str | None = None

    # NASA Open APIs key (api.nasa.gov), used by the space_watch plugin
    # (NeoWs asteroids + DONKI space weather) and, optionally, epic_earth.
    # DEMO_KEY works but is limited to ~30 requests/hour per IP.
    nasa_api_key: str | None = None

    # Discord bot token, used by the discord plugin (discord.com/developers/applications).
    discord_bot_token: str | None = None

    # adsb.lol API key, used by the flights plugin (adsb.lol/request; free).
    # Optional: without one adsb.lol allows 500 requests/day per IP, and the
    # plugin paces itself to stay under whatever limit adsb.lol reports.
    adsb_lol_api_key: str | None = None

    # Google Calendar OAuth client (console.cloud.google.com), used by the
    # calendar plugin. The redirect URI registered with Google must be
    # `{backend_public_url}/api/calendar/auth/callback`.
    google_calendar_client_id: str | None = None
    google_calendar_client_secret: str | None = None
    backend_public_url: str = "http://localhost:8000"

    # Microsoft 365 / Outlook Calendar OAuth app registration
    # (portal.azure.com -> Microsoft Entra ID -> App registrations), used by
    # the calendar plugin when a widget's `provider` setting is "microsoft".
    # The redirect URI registered with Microsoft must be
    # `{backend_public_url}/api/calendar/auth/microsoft/callback`.
    microsoft_calendar_client_id: str | None = None
    microsoft_calendar_client_secret: str | None = None

    # Generic CalDAV calendar (iCloud, Fastmail, Nextcloud, most self-hosted
    # servers), used by the calendar plugin when a widget's `provider` setting
    # is "caldav". No OAuth app registration needed — just a server URL and
    # an account (usually an app-specific password).
    caldav_url: str | None = None
    caldav_username: str | None = None
    caldav_password: str | None = None

    # Comma-separated list of allowed browser origins for the frontend, e.g.
    # "http://localhost:5173,http://192.168.1.50:3000" — lets a kiosk and a
    # phone/desktop browser reach the same backend from different origins at
    # once, and lets frontend/backend run on different hosts without the
    # backend rejecting the frontend's actual origin.
    cors_origin: str = "http://localhost:5173"

    @field_validator("cors_origin")
    @classmethod
    def validate_cors_origin(cls, v: str) -> str:
        # main.py always sets allow_credentials=True for the device/session
        # cookies, and Starlette reflects the request's actual Origin back
        # verbatim for a credentialed "*" — silently permitting any site to
        # make authenticated cross-origin requests. Reject it outright rather
        # than let that combination ship unnoticed.
        if any(origin.strip() == "*" for origin in v.split(",")):
            raise ValueError("cors_origin may not be '*' (or include '*') since credentials are always allowed")
        return v

    # Regex for origins allowed by CORS. Matches localhost, loopback, private
    # RFC 1918 LAN subnets (10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16), and
    # .local mDNS hostnames on any port by default.
    cors_origin_regex: str | None = (
        r"^https?://(localhost|127\.0\.0\.1|0\.0\.0\.0|"
        r"10\.\d{1,3}\.\d{1,3}\.\d{1,3}|"
        r"192\.168\.\d{1,3}\.\d{1,3}|"
        r"172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}|"
        r"[a-zA-Z0-9-]+\.local)"
        r"(:\d+)?$"
    )

    # "owner/repo" the update checker polls GitHub releases for
    # (app/update_check.py). Defaults to upstream; forks should override
    # this so they check their own releases instead of upstream's.
    github_repo: str = "AndyG-0/tilora"

    # Flags for the device/session cookies (app/auth.py). Default to a
    # same-host, HTTP-friendly LAN kiosk deployment (frontend/backend split
    # only by port — cookie "site" ignores port, so SameSite=Lax still
    # crosses that split). If frontend and backend are deployed on genuinely
    # different hosts, cross-site cookies require SameSite=None + Secure,
    # which in turn requires real TLS — override both once a reverse proxy
    # terminates it.
    cookie_secure: bool = False
    cookie_samesite: str = "lax"
    # Prefix for the device/session cookie names (`<prefix>_device`,
    # `<prefix>_session`, see app/auth.py). Browsers scope cookies by host,
    # not port, so two Tilora instances on one host (e.g. throwaway preview
    # copies, see .preview/) would otherwise overwrite each other's login.
    # Leave the default for a normal install.
    cookie_name_prefix: str = "tilora"

    @field_validator("cookie_name_prefix")
    @classmethod
    def validate_cookie_name_prefix(cls, v: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", v):
            raise ValueError("cookie_name_prefix may only contain letters, digits, '_' and '-' (1-64 characters)")
        return v

    # Root logger level (standard `logging` names: "DEBUG", "INFO", "WARNING",
    # "ERROR"). See app/logging_config.py.
    log_level: str = "INFO"

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origin.split(",") if origin.strip()]


settings = Settings()

# Global settings a user can edit at runtime from the UI (AI provider/keys,
# timezone), keyed the same as the `Settings` fields above.
APP_SETTINGS_KEYS = (
    "ai_model",
    "ai_reasoning_effort",
    "ai_agent_name",
    "searxng_url",
    "timezone",
    "anthropic_api_key",
    "openai_api_key",
    "gemini_api_key",
    "openai_tts_enabled",
    "openai_tts_model",
    "openai_stt_enabled",
    "openai_stt_model",
    "piper_tts_enabled",
    "piper_server_url",
    "piper_voices",
    "tmdb_api_key",
    "artificial_analysis_api_key",
    "nasa_api_key",
    "adsb_lol_api_key",
    "discord_bot_token",
    "google_calendar_client_id",
    "google_calendar_client_secret",
    "microsoft_calendar_client_id",
    "microsoft_calendar_client_secret",
    "caldav_url",
    "caldav_username",
    "caldav_password",
)

# The subset of APP_SETTINGS_KEYS that hold credentials/tokens rather than
# plain preferences — encrypted at rest by app.storage.db (see app.crypto)
# and never echoed back verbatim by the settings API (see
# app.api.settings._public_shape, which only exposes a `has_<key>` flag for
# these).
SECRET_APP_SETTINGS_KEYS = (
    "anthropic_api_key",
    "openai_api_key",
    "gemini_api_key",
    "tmdb_api_key",
    "artificial_analysis_api_key",
    "nasa_api_key",
    "adsb_lol_api_key",
    "discord_bot_token",
    "google_calendar_client_id",
    "google_calendar_client_secret",
    "microsoft_calendar_client_id",
    "microsoft_calendar_client_secret",
    "caldav_password",
)


# .env-backed keys never change at runtime; only DB overrides (the
# app_settings table) can, and PATCH /api/settings invalidates this key
# immediately on write (see app.api.settings.update_settings). This TTL is
# just a safety net against staleness from a write made outside that
# endpoint, not a bound on normal-path staleness — mirrors
# _LOCALE_CACHE_TTL_SECONDS in app.api.widgets.
EFFECTIVE_SETTINGS_CACHE_KEY = "effective-settings"
_EFFECTIVE_SETTINGS_CACHE_TTL_SECONDS = 3600


async def effective_settings() -> dict[str, Any]:
    """`.env`-backed defaults with runtime (DB-persisted) overrides layered on top.

    Mirrors how `load_plugins` in `main.py` layers `get_widget_settings`
    overrides onto `dashboard.yaml` — lets a key or timezone entered in the
    UI take effect without restarting the backend.
    """
    from app.storage.db import get_app_settings

    async def fetch() -> dict[str, Any]:
        base = {key: getattr(settings, key) for key in APP_SETTINGS_KEYS}
        overrides = await asyncio.to_thread(get_app_settings)
        return {**base, **overrides}

    return await cached_call(EFFECTIVE_SETTINGS_CACHE_KEY, _EFFECTIVE_SETTINGS_CACHE_TTL_SECONDS, fetch)


def resolve_timezone(timezone_name: str) -> ZoneInfo:
    """A `ZoneInfo` for `timezone_name`, falling back to UTC if unrecognized.

    Shared by every plugin that needs to reason about "today" in the
    dashboard's configured timezone (sports, discord, calendar, clock, date).
    """
    try:
        return ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


DEFAULT_TABS: list[dict[str, Any]] = [{"id": "default", "name": "Dashboard"}]


def resolve_tabs(config: dict[str, Any]) -> list[dict[str, Any]]:
    """The configured `tabs:` list, or a single synthesized default tab.

    Pure (takes an already-loaded config) so callers that load the config
    themselves compose cleanly with tests that monkeypatch
    `load_dashboard_config`.
    """
    return config.get("tabs") or DEFAULT_TABS


class DashboardConfigError(ValueError):
    """dashboard.yaml is missing a required field or has the wrong shape.

    Raised at load time so a config typo surfaces as one clear message
    (which widget, which field) instead of a bare `KeyError`/`TypeError`
    from whichever unrelated code first touches the malformed entry.
    """


_REQUIRED_LAYOUT_KEYS = ("col", "row", "colSpan", "rowSpan")


def _validate_dashboard_config(config: Any) -> None:
    if not isinstance(config, dict):
        raise DashboardConfigError("dashboard.yaml must be a mapping at the top level")

    widgets = config.get("widgets", [])
    if not isinstance(widgets, list):
        raise DashboardConfigError("dashboard.yaml's 'widgets' key must be a list")

    seen_ids: set[str] = set()
    for i, widget in enumerate(widgets):
        if not isinstance(widget, dict):
            raise DashboardConfigError(f"dashboard.yaml widgets[{i}] must be a mapping")

        widget_id = widget.get("id")
        if not isinstance(widget_id, str) or not widget_id:
            raise DashboardConfigError(f"dashboard.yaml widgets[{i}] is missing a non-empty 'id'")
        if widget_id in seen_ids:
            raise DashboardConfigError(f"dashboard.yaml has a duplicate widget id '{widget_id}'")
        seen_ids.add(widget_id)

        if not isinstance(widget.get("type"), str) or not widget["type"]:
            raise DashboardConfigError(f"widget '{widget_id}' is missing a non-empty 'type'")

        layout = widget.get("layout")
        if not isinstance(layout, dict) or any(not isinstance(layout.get(key), int) for key in _REQUIRED_LAYOUT_KEYS):
            raise DashboardConfigError(
                f"widget '{widget_id}' has an invalid 'layout' — expected integer {', '.join(_REQUIRED_LAYOUT_KEYS)}"
            )

    tabs = config.get("tabs")
    if tabs is not None:
        if not isinstance(tabs, list):
            raise DashboardConfigError("dashboard.yaml's 'tabs' key must be a list")
        for i, tab in enumerate(tabs):
            if not isinstance(tab, dict) or not isinstance(tab.get("id"), str) or not tab["id"]:
                raise DashboardConfigError(f"dashboard.yaml tabs[{i}] is missing a non-empty 'id'")


def load_dashboard_config() -> dict[str, Any]:
    with open(DASHBOARD_CONFIG_PATH) as f:
        config = yaml.safe_load(f)
    _validate_dashboard_config(config)
    return config


def widget_config(widget_id: str) -> dict[str, Any]:
    config = load_dashboard_config()
    for widget in config.get("widgets", []):
        if widget["id"] == widget_id:
            return widget
    raise KeyError(f"No widget configured with id '{widget_id}'")


def list_widget_configs(config: dict[str, Any]) -> list[dict[str, Any]]:
    """dashboard.yaml's `widgets:` merged with every UI-added widget.

    Mirrors how `get_widget_settings`/`get_widget_layout` layer DB overrides
    onto individual YAML-defined widgets, but for the widget *list* itself —
    lets an add from the UI take effect without a backend restart, in both
    `main.py:load_plugins` (which needs a `Plugin` instance for every widget
    that exists, regardless of who can currently see it) and
    `app/api/widgets.py` (which additionally filters this list down to what
    the requesting user should see — see
    `app.api.widgets._widget_is_visible`). Deliberately does *not*
    filter by hidden/removed state itself, since "does this widget exist" and
    "should this viewer see it" are different questions — see
    CONTRIBUTING.md's settings-tiers section.

    A UI-added widget's `owner_user_id` is `None` for one added before
    ownership tracking existed (grandfathered as visible to everyone) or set
    to the user who owns it — see the
    `custom_widgets` table comment in app.storage.db.
    """
    from app.storage.db import list_custom_widgets

    widgets = list(config.get("widgets", []))
    for custom in list_custom_widgets():
        entry = {
            "id": custom["id"],
            "type": custom["type"],
            "enabled": True,
            "layout": custom["layout"],
            "settings": {},
            "owner_user_id": custom["owner_user_id"],
        }
        if custom["tab"] is not None:
            entry["tab"] = custom["tab"]
        widgets.append(entry)
    return widgets
