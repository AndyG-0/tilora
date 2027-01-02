"""Speedtest plugin: periodic download/upload/ping measurements.

Like AIInsightsPlugin, this doesn't measure anything live on each request —
a full speedtest takes tens of seconds, far too slow for a dashboard poll.
its `jobs()` hook has `app.scheduler` run it on an interval and persist
each result; `get_summary`/`get_detail` just read what's already recorded.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from apscheduler.triggers.interval import IntervalTrigger

from app.integrations import speedtest_runner
from app.plugins.base import JobSpec, Plugin
from app.storage import db

logger = logging.getLogger(__name__)

_EMPTY_RUN_FIELDS = {
    "ran_at": None,
    "download_mbps": None,
    "upload_mbps": None,
    "ping_ms": None,
    "server_name": None,
}

# Runs shown in the tile's sparkline.
_SPARKLINE_RUNS = 20


class SpeedtestPlugin(Plugin):
    id = "speedtest"
    name = "Speedtest"
    refresh_interval_seconds = 300
    supports_run_now = True
    default_settings = {
        "title": "Speedtest",
        "interval_minutes": 60,
    }

    @property
    def interval_minutes(self) -> int:
        return self.config["settings"].get("interval_minutes", 60)

    def validate_settings(self, payload: dict[str, Any]) -> None:
        # A bad interval would otherwise be saved and then fail when the job
        # is rescheduled (and again on every startup).
        if "interval_minutes" in payload:
            raw = payload["interval_minutes"]
            if isinstance(raw, bool) or not isinstance(raw, int) or raw < 1:
                raise ValueError("interval_minutes must be a positive integer")

    def jobs(self) -> list[JobSpec]:
        return [
            JobSpec(
                id=f"speedtest:{self.id}",
                func=self.run_now,
                trigger=IntervalTrigger(minutes=self.interval_minutes),
                options={"max_instances": 1, "coalesce": True},
            )
        ]

    def needs_reschedule(self, changed_keys: set[str]) -> bool:
        return "interval_minutes" in changed_keys

    async def run_now(self) -> None:
        try:
            result = await asyncio.to_thread(speedtest_runner.run_speedtest)
            await asyncio.to_thread(db.record_speedtest_run, self.id, **result)
            logger.info("Speedtest widget '%s' ran successfully", self.id)
        except Exception:
            logger.exception("Speedtest widget '%s' failed to run", self.id)

    async def get_summary(self) -> dict[str, Any]:
        title = self.config["settings"].get("title", self.name)
        history = await asyncio.to_thread(db.speedtest_run_history, self.id, _SPARKLINE_RUNS)
        if not history:
            return {"title": title, **_EMPTY_RUN_FIELDS, "recent": []}
        recent = [
            {"ran_at": run["ran_at"], "download_mbps": run["download_mbps"], "upload_mbps": run["upload_mbps"]}
            for run in reversed(history)
        ]
        return {"title": title, **history[0], "recent": recent}

    async def get_detail(self) -> dict[str, Any]:
        summary = await self.get_summary()
        summary.pop("recent", None)
        return {
            **summary,
            "history": await asyncio.to_thread(db.speedtest_run_history, self.id),
            "interval_minutes": self.interval_minutes,
        }
