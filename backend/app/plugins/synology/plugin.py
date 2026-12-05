"""Synology plugin: storage volume usage and basic system info from a
Synology DSM NAS (see `app/integrations/synology_client.py` for the
session-auth flow against DSM's Web API).

Connects via a DSM user account's username/password; until connected,
get_summary/get_detail return a not-connected state rather than raising, so
the widget degrades gracefully.
"""

from __future__ import annotations

import logging
from typing import Any, ClassVar

from app.integrations import synology_client
from app.plugins.base import Plugin, ToolDef
from app.storage.cache import cached_call

# Model/uptime/temperature barely change; don't re-ask DSM on every 60s poll.
_SYSTEM_INFO_TTL_SECONDS = 300

_LOGGER = logging.getLogger(__name__)


class SynologyPlugin(Plugin):
    id = "synology"
    name = "Synology"
    refresh_interval_seconds = 60
    network_integration_type = "synology"
    network_default_settings: ClassVar[dict[str, Any]] = {
        "host": "",
        "port": 5000,
        "use_https": False,
        "username": "",
        "password": "",
    }
    secret_setting_keys: ClassVar[frozenset[str]] = frozenset({"password"})

    def _is_connected(self) -> bool:
        return synology_client.is_configured(self.config["settings"])

    async def _storage(self) -> tuple[dict[str, list[dict[str, Any]]], str | None]:
        empty: dict[str, list[dict[str, Any]]] = {"volumes": [], "disks": [], "pools": []}
        if not self._is_connected():
            return empty, None
        try:
            overview = await synology_client.get_storage_overview(self.config["settings"], self.id)
        except synology_client.SynologyError as exc:
            _LOGGER.warning("Could not fetch storage volumes for widget '%s': %s", self.id, exc)
            return empty, str(exc)
        return overview, None

    async def _optional(self, label: str, fetch: Any) -> dict[str, Any]:
        """Extra tile sections are best-effort: a failure (e.g. a non-admin
        DSM account denied the utilization API) hides that section only."""
        try:
            return await fetch()
        except synology_client.SynologyError as exc:
            _LOGGER.debug("Synology %s unavailable for widget '%s': %s", label, self.id, exc)
            return {}

    @staticmethod
    def _disk_health(disks: list[dict[str, Any]]) -> dict[str, Any]:
        temps = [d["temperature_celsius"] for d in disks if d.get("temperature_celsius") is not None]
        healthy = [
            d for d in disks if d.get("status") == "normal" and d.get("smart_status") in (None, "normal", "safe")
        ]
        return {
            "disk_count": len(disks),
            "disks_ok": len(healthy),
            "max_disk_temp_celsius": max(temps) if temps else None,
        }

    def _build_summary(self, connected: bool, volumes: list[dict[str, Any]], error: str | None) -> dict[str, Any]:
        result: dict[str, Any] = {
            "connected": connected,
            "volumes": [
                {
                    "name": v["name"],
                    "used_percent": v["used_percent"],
                    "status": v["status"],
                    "used_bytes": v.get("used_bytes", 0),
                    "total_bytes": v.get("total_bytes", 0),
                }
                for v in volumes
            ],
            **self._safe_settings(),
        }
        if error:
            result["error"] = error
        return result

    async def get_summary(self) -> dict[str, Any]:
        connected = self._is_connected()
        storage, error = await self._storage()
        summary = self._build_summary(connected, storage["volumes"], error)
        if not connected or error:
            return summary

        settings = self.config["settings"]
        utilization = await self._optional("utilization", lambda: synology_client.get_utilization(settings, self.id))
        system_info = await self._optional(
            "system info",
            lambda: cached_call(
                f"synology:system_info:{self.id}",
                _SYSTEM_INFO_TTL_SECONDS,
                lambda: synology_client.get_system_info(settings, self.id),
            ),
        )
        return {
            **summary,
            **self._disk_health(storage["disks"]),
            "cpu_percent": utilization.get("cpu_percent"),
            "mem_percent": utilization.get("mem_percent"),
            "net_rx_bps": utilization.get("net_rx_bps"),
            "net_tx_bps": utilization.get("net_tx_bps"),
            "model": system_info.get("model"),
            "uptime": system_info.get("uptime"),
            "temperature_celsius": system_info.get("temperature_celsius"),
        }

    @staticmethod
    def _empty_system_info() -> dict[str, Any]:
        return {"model": None, "uptime": None, "temperature_celsius": None}

    async def get_detail(self) -> dict[str, Any]:
        connected = self._is_connected()
        storage, error = await self._storage()
        volumes = storage["volumes"]
        summary = self._build_summary(connected, volumes, error)
        if not connected or error:
            return {**summary, "volumes": [], "disks": [], "pools": [], **self._empty_system_info()}

        try:
            system_info = await synology_client.get_system_info(self.config["settings"], self.id)
        except synology_client.SynologyError as exc:
            _LOGGER.warning("Could not fetch system info for widget '%s': %s", self.id, exc)
            return {
                **summary,
                "error": str(exc),
                "volumes": volumes,
                "disks": storage["disks"],
                "pools": storage["pools"],
                **self._empty_system_info(),
            }

        if system_info.get("temperature_celsius") is None:
            # DSM's SYNO.Core.System.info often withholds CPU temperature
            # from non-admin accounts rather than returning an error — this
            # is the only signal we get, so log it for diagnosability.
            _LOGGER.debug(
                "Synology system info fetched successfully but temperature_celsius was missing "
                "(widget_id=%s) — DSM may be withholding it from a non-admin account.",
                self.id,
            )

        return {**summary, "volumes": volumes, "disks": storage["disks"], "pools": storage["pools"], **system_info}

    def get_ai_tools(self) -> list[ToolDef]:
        async def get_synology_storage_status() -> dict[str, Any]:
            return await self.get_summary()

        return [
            ToolDef(
                name="get_synology_storage_status",
                description="Get the Synology NAS's storage volumes, each volume's used percentage "
                "and health status, and whether the NAS is currently reachable.",
                parameters={"type": "object", "properties": {}},
                handler=get_synology_storage_status,
            )
        ]
