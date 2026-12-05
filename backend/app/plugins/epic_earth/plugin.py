"""EPIC Earth: the whole sunlit Earth, photographed by NASA's EPIC camera on
the DSCOVR spacecraft a million miles out.

EPIC takes a dozen or so frames a day as Earth turns; the tile cycles through
the latest day's frames so the planet appears to rotate. Images come from
NASA's keyless EPIC archive (see app.integrations.nasa_open_api_client), so
this tile needs no API key. Image URLs point straight at the public archive:
no key or proxy is involved.
"""

from __future__ import annotations

import logging
from typing import Any, ClassVar

from app.integrations import nasa_open_api_client as nasa
from app.plugins.base import Plugin
from app.plugins.health import error_fields

logger = logging.getLogger(__name__)

_DEFAULT_CYCLE_SECONDS = 8
_MIN_CYCLE_SECONDS = 2
_MAX_CYCLE_SECONDS = 120


class EpicEarthPlugin(Plugin):
    id = "epic_earth"
    name = "EPIC Earth"
    # EPIC publishes a new day of frames roughly daily, a day or two behind.
    refresh_interval_seconds = 3 * 3600
    default_settings: ClassVar[dict[str, Any]] = {
        "title": "EPIC Earth",
        "collection": "natural",
        "cycle_seconds": _DEFAULT_CYCLE_SECONDS,
    }

    def _settings(self) -> dict[str, Any]:
        return {**self.default_settings, **self.config.get("settings", {})}

    @property
    def collection(self) -> str:
        value = self._settings().get("collection")
        return value if value in nasa.EPIC_COLLECTIONS else "natural"

    @property
    def cycle_seconds(self) -> int:
        try:
            value = int(self._settings().get("cycle_seconds", _DEFAULT_CYCLE_SECONDS))
        except (TypeError, ValueError):
            value = _DEFAULT_CYCLE_SECONDS
        return max(_MIN_CYCLE_SECONDS, min(value, _MAX_CYCLE_SECONDS))

    async def get_summary(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "title": self._settings().get("title") or self.name,
            "collection": self.collection,
            "cycle_seconds": self.cycle_seconds,
            "date": None,
            "images": [],
        }
        try:
            latest = await nasa.get_epic_latest(self.collection)
        except nasa.NASAApiError as exc:
            logger.warning("Could not fetch EPIC images for widget '%s': %s", self.id, exc)
            return {**result, **error_fields(str(exc), exc.code)}  # type: ignore[arg-type]
        return {**result, **latest}

    async def get_detail(self) -> dict[str, Any]:
        return await self.get_summary()
