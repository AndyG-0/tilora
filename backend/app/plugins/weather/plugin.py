"""Weather plugin, backed by Open-Meteo (no API key required)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, ClassVar

import httpx
from apscheduler.triggers.interval import IntervalTrigger

from app.i18n import t
from app.integrations import nws_client
from app.plugins.base import JobSpec, Plugin, ToolDef, registry
from app.storage import db
from app.storage.cache import cache, cached_call

logger = logging.getLogger(__name__)

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"

# The severe-weather scheduler job (every 15min per widget, see
# WeatherPlugin.check_severe_weather) fetches the same forecast as
# get_summary/get_detail's request path -- cache it briefly so the two don't
# double the Open-Meteo call volume when both happen close together.
_FORECAST_CACHE_TTL_SECONDS = 300

# The Alert plugin's fixed widget id (see app.plugins.alert.plugin) — severe
# weather signals are raised onto it directly, the same way POST /api/alerts
# does, rather than through the AI tool-calling layer.
ALERT_WIDGET_ID = "alert"
_SEVERE_WEATHER_ALERT_EXPIRES_MINUTES = 360
_SEVERE_WEATHER_CHECK_INTERVAL_MINUTES = 15

# Open-Meteo's pollen fields only cover Europe — requested anyway since the
# API just omits/nulls them elsewhere, which _fetch_air_quality() filters out.
_POLLEN_FIELDS = ("alder_pollen", "birch_pollen", "grass_pollen", "mugwort_pollen", "olive_pollen", "ragweed_pollen")

# US AQI breakpoints (airnow.gov), used both for the category label and to
# pick which pollutant is driving the reading.
_AQI_CATEGORY_BREAKPOINTS = (
    (50, "weather.air_quality.good"),
    (100, "weather.air_quality.moderate"),
    (150, "weather.air_quality.unhealthy_sensitive"),
    (200, "weather.air_quality.unhealthy"),
    (300, "weather.air_quality.very_unhealthy"),
)
_AQI_CATEGORY_HAZARDOUS = "weather.air_quality.hazardous"

# Rough "good" ceilings (µg/m³) for each pollutant, used only to pick which
# one is most elevated relative to its own healthy range — not a real EPA
# sub-index calculation.
_POLLUTANT_GOOD_CEILING = {"pm2_5": 12.0, "pm10": 54.0, "ozone": 100.0}


def _aqi_category_for(us_aqi: float, locale: str) -> str:
    for ceiling, key in _AQI_CATEGORY_BREAKPOINTS:
        if us_aqi <= ceiling:
            return t(key, locale)
    return t(_AQI_CATEGORY_HAZARDOUS, locale)


def _primary_pollutant(current: dict[str, Any]) -> str | None:
    ratios = {
        name: current[name] / ceiling
        for name, ceiling in _POLLUTANT_GOOD_CEILING.items()
        if current.get(name) is not None
    }
    return max(ratios, key=ratios.get) if ratios else None


# https://open-meteo.com/en/docs#weathervariables (WMO weather codes)
_CONDITION_KEY_BY_CODE = {
    0: "weather.condition.clear_sky",
    1: "weather.condition.mainly_clear",
    2: "weather.condition.partly_cloudy",
    3: "weather.condition.overcast",
    45: "weather.condition.fog",
    48: "weather.condition.depositing_rime_fog",
    51: "weather.condition.light_drizzle",
    53: "weather.condition.moderate_drizzle",
    55: "weather.condition.dense_drizzle",
    61: "weather.condition.slight_rain",
    63: "weather.condition.moderate_rain",
    65: "weather.condition.heavy_rain",
    71: "weather.condition.slight_snow",
    73: "weather.condition.moderate_snow",
    75: "weather.condition.heavy_snow",
    80: "weather.condition.slight_rain_showers",
    81: "weather.condition.moderate_rain_showers",
    82: "weather.condition.violent_rain_showers",
    95: "weather.condition.thunderstorm",
}


def _condition_for(code: int, locale: str) -> str:
    key = _CONDITION_KEY_BY_CODE.get(code, "weather.condition.unknown")
    return t(key, locale)


# WMO codes worth flagging as severe, used as a forecast-based fallback for
# non-US locations (NWS only covers the US, so nws_client returns nothing
# there) — see _forecast_severe_weather_signals.
_SEVERE_WEATHER_EVENT_BY_CODE = {
    95: "Thunderstorm",
    96: "Thunderstorm with hail",
    99: "Severe thunderstorm with hail",
    75: "Heavy snow",
}
_HIGH_WIND_THRESHOLD_MPH = 50.0


def _forecast_severe_weather_signals(daily: dict[str, Any], location_name: str) -> list[dict[str, str]]:
    dates = daily["time"]
    codes = daily["weather_code"]
    winds = daily.get("wind_speed_10m_max") or [None] * len(dates)
    signals: list[dict[str, str]] = []
    for i, date in enumerate(dates):
        event = _SEVERE_WEATHER_EVENT_BY_CODE.get(codes[i])
        if event is not None:
            signals.append(
                {
                    "key": f"forecast:{date}:code:{codes[i]}",
                    "severity": "warning",
                    "message": f"{event} expected {date} for {location_name}.",
                }
            )
        wind = winds[i] if i < len(winds) else None
        if wind is not None and wind >= _HIGH_WIND_THRESHOLD_MPH:
            signals.append(
                {
                    "key": f"forecast:{date}:wind",
                    "severity": "warning",
                    "message": f"High winds expected {date} for {location_name} (up to {round(wind)} mph).",
                }
            )
    return signals


def _map_nws_severity(nws_severity: str | None) -> str:
    if nws_severity in ("Extreme", "Severe"):
        return "critical"
    if nws_severity == "Moderate":
        return "warning"
    return "info"


_SUMMARY_HOURLY_COUNT = 8


class WeatherPlugin(Plugin):
    id = "weather"
    name = "Weather"
    refresh_interval_seconds = 600
    # Each household member cares about their own location, not a shared
    # one — see Plugin.settings_scope.
    settings_scope = "personal"
    # A widget added via the UI has no dashboard.yaml entry to source
    # settings from, so it starts here — same Fort Worth, TX default as
    # dashboard.example.yaml — and the user swaps in their own city via the
    # detail view's "Change city" search. Without this, a freshly-added
    # widget has no latitude/longitude and 500s before that UI can load.
    default_settings: ClassVar[dict[str, Any]] = {
        "latitude": 32.7555,
        "longitude": -97.3308,
        "location_name": "Fort Worth, TX",
        "units": "fahrenheit",
        "severe_weather_alerts": True,
    }

    async def _fetch(self) -> dict[str, Any]:
        settings = self.config["settings"]
        temp_unit = "fahrenheit" if settings.get("units", "fahrenheit") == "fahrenheit" else "celsius"
        params = {
            "latitude": settings["latitude"],
            "longitude": settings["longitude"],
            "current": "temperature_2m,weather_code,is_day",
            "hourly": "temperature_2m,weather_code",
            "daily": "temperature_2m_max,temperature_2m_min,weather_code,wind_speed_10m_max",
            "temperature_unit": temp_unit,
            "wind_speed_unit": "mph",
            "timezone": "auto",
            "forecast_days": 5,
        }

        async def fetch() -> dict[str, Any]:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.get(FORECAST_URL, params=params)
                response.raise_for_status()
                return response.json()

        key = f"weather:forecast:{settings['latitude']}:{settings['longitude']}:{temp_unit}"
        return await cached_call(key, _FORECAST_CACHE_TTL_SECONDS, fetch)

    def _build_summary(self, current: dict[str, Any]) -> dict[str, Any]:
        return {
            "location_name": self.config["settings"].get("location_name", "Your location"),
            "temperature": current["temperature_2m"],
            "condition": _condition_for(current["weather_code"], self.locale),
            "weather_code": current["weather_code"],
            "is_day": bool(current["is_day"]),
        }

    def _today_and_hourly(self, data: dict[str, Any]) -> dict[str, Any]:
        """Today's high/low and the next hours, for larger tiles. Open-Meteo
        returns local (timezone=auto) ISO times, so plain string comparison
        against current.time orders them correctly."""
        extra: dict[str, Any] = {"high": None, "low": None, "hourly": []}
        daily = data.get("daily") or {}
        if daily.get("temperature_2m_max"):
            extra["high"] = daily["temperature_2m_max"][0]
            extra["low"] = daily["temperature_2m_min"][0]
        hourly = data.get("hourly") or {}
        times = hourly.get("time") or []
        now = (data.get("current") or {}).get("time") or ""
        upcoming = [i for i, t in enumerate(times) if t > now][:_SUMMARY_HOURLY_COUNT]
        extra["hourly"] = [
            {
                "time": times[i],
                "temperature": hourly["temperature_2m"][i],
                "weather_code": hourly["weather_code"][i],
            }
            for i in upcoming
        ]
        return extra

    async def get_summary(self) -> dict[str, Any]:
        data = await self._fetch()
        return {**self._build_summary(data["current"]), **self._today_and_hourly(data)}

    async def _fetch_air_quality(self) -> dict[str, Any] | None:
        settings = self.config["settings"]
        params = {
            "latitude": settings["latitude"],
            "longitude": settings["longitude"],
            "current": "us_aqi,pm2_5,pm10,ozone," + ",".join(_POLLEN_FIELDS),
            "timezone": "auto",
        }
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.get(AIR_QUALITY_URL, params=params)
                response.raise_for_status()
                current = response.json()["current"]
        except httpx.HTTPError as exc:
            logger.warning("Could not fetch air quality for widget '%s': %s", self.id, exc)
            return None

        if current.get("us_aqi") is None:
            return None

        result = {
            "us_aqi": current["us_aqi"],
            "us_aqi_category": _aqi_category_for(current["us_aqi"], self.locale),
            "pm2_5": current.get("pm2_5"),
            "pm10": current.get("pm10"),
            "ozone": current.get("ozone"),
            "primary_pollutant": _primary_pollutant(current),
        }
        pollen = {field: current[field] for field in _POLLEN_FIELDS if current.get(field) is not None}
        if pollen:
            result["pollen"] = pollen
        return result

    async def get_detail(self) -> dict[str, Any]:
        data = await self._fetch()
        daily = data["daily"]
        forecast = [
            {
                "date": daily["time"][i],
                "high": daily["temperature_2m_max"][i],
                "low": daily["temperature_2m_min"][i],
                "condition": _condition_for(daily["weather_code"][i], self.locale),
                "weather_code": daily["weather_code"][i],
            }
            for i in range(len(daily["time"]))
        ]
        summary = self._build_summary(data["current"])
        settings = self.config["settings"]
        detail = {
            **summary,
            "daily_forecast": forecast,
            "severe_weather_alerts": settings.get("severe_weather_alerts", True),
            "latitude": settings["latitude"],
            "longitude": settings["longitude"],
        }
        air_quality = await self._fetch_air_quality()
        if air_quality is not None:
            detail["air_quality"] = air_quality
        return detail

    def jobs(self) -> list[JobSpec]:
        return [
            JobSpec(
                id=f"severe-weather:{self.id}",
                func=self.check_severe_weather,
                trigger=IntervalTrigger(minutes=_SEVERE_WEATHER_CHECK_INTERVAL_MINUTES),
                options={"max_instances": 1, "coalesce": True},
            )
        ]

    async def check_severe_weather(self) -> None:
        """The severe-weather job: raise each new signal onto the Alert widget.

        `severe_weather_alerts` is read on every run rather than deciding
        whether the job exists, so toggling it needs no reschedule.
        """
        if not self.config["settings"].get("severe_weather_alerts", True):
            return
        if registry.get(ALERT_WIDGET_ID) is None:
            logger.debug("No Alert widget registered — skipping severe weather check for '%s'", self.id)
            return

        try:
            signals = await self.get_severe_weather_signals()
        except Exception:
            logger.exception("Severe weather check failed for widget '%s'", self.id)
            return

        for signal in signals:
            already_seen = await asyncio.to_thread(db.has_seen_severe_weather_alert, self.id, signal["key"])
            if already_seen:
                continue
            await asyncio.to_thread(
                db.create_alert,
                ALERT_WIDGET_ID,
                signal["message"],
                signal["severity"],
                _SEVERE_WEATHER_ALERT_EXPIRES_MINUTES,
            )
            await asyncio.to_thread(db.mark_severe_weather_alert_seen, self.id, signal["key"])
            cache.delete_prefix(f"summary:{ALERT_WIDGET_ID}:")
            cache.delete_prefix(f"detail:{ALERT_WIDGET_ID}:")
            logger.info("Severe weather alert raised for widget '%s': %s", self.id, signal["key"])

    async def get_severe_weather_signals(self) -> list[dict[str, str]]:
        """Combined severe-weather signals for check_severe_weather().

        Live NWS alerts (US only) plus a WMO-weather-code/wind-speed
        heuristic derived from the forecast (works everywhere, since NWS
        doesn't cover locations outside the US) — see nws_client and
        _forecast_severe_weather_signals. Each signal has a stable `key` the
        caller uses to dedup against `db.severe_weather_seen`. Best-effort:
        a failure fetching either source is logged and simply yields fewer
        signals rather than raising, since this backs a background poll.
        """
        settings = self.config["settings"]
        location_name = settings.get("location_name", "your location")
        signals: list[dict[str, str]] = []

        try:
            alerts = await nws_client.get_active_alerts(settings["latitude"], settings["longitude"])
        except nws_client.NWSError as exc:
            logger.warning("Could not fetch NWS alerts for widget '%s': %s", self.id, exc)
            alerts = []
        signals.extend(
            {
                "key": f"nws:{alert['id']}",
                "severity": _map_nws_severity(alert.get("severity")),
                "message": alert.get("headline") or alert.get("event") or "Severe weather alert",
            }
            for alert in alerts
        )

        try:
            data = await self._fetch()
        except httpx.HTTPError as exc:
            logger.warning("Could not fetch forecast for severe-weather check on widget '%s': %s", self.id, exc)
            return signals
        signals.extend(_forecast_severe_weather_signals(data["daily"], location_name))
        return signals

    def get_ai_tools(self) -> list[ToolDef]:
        async def get_weather_summary() -> dict[str, Any]:
            return await self.get_summary()

        async def show_weather_detail() -> dict[str, Any]:
            return {"widget_id": self.id, "panel": None}

        suffix = "" if self.id == "weather" else f"_{self.id.replace('-', '_')}"
        location_name = self.config["settings"].get("location_name")
        desc = (
            f"Get the current temperature and weather condition for {location_name}."
            if location_name
            else "Get the current temperature and weather condition for the dashboard's configured location."
        )
        detail_desc = (
            f"Bring up the Weather tile's detail page for {location_name} on the user's screen, in "
            "addition to answering in words. Call this whenever the user asks about the weather, "
            "forecast, or air quality for this location. Do not call this if the user names a different "
            "city or place."
            if location_name
            else (
                "Bring up the Weather tile's detail page on the user's screen whenever the user asks "
                "about the weather, forecast, or air quality, in addition to answering in words."
            )
        )
        return [
            ToolDef(
                name=f"get_weather_summary{suffix}",
                description=desc,
                parameters={"type": "object", "properties": {}},
                handler=get_weather_summary,
            ),
            ToolDef(
                name=f"show_weather_detail{suffix}",
                description=detail_desc,
                parameters={"type": "object", "properties": {}},
                handler=show_weather_detail,
                is_navigation=True,
            ),
        ]
