"""AI Insights plugin: a scheduled prompt whose result is shown as a widget.

Unlike other plugins, this one doesn't fetch its own data live on each
request — its `jobs()` hook has `app.scheduler` run its prompt on a cron and
persist the result to SQLite. `get_summary`/`get_detail` just read the
latest persisted run.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from apscheduler.triggers.cron import CronTrigger

from app.ai import assistant
from app.i18n import DEFAULT_LOCALE, LANGUAGE_NAMES, t
from app.plugins.base import JobSpec, Plugin
from app.storage import db

logger = logging.getLogger(__name__)


async def _resolve_ai_widget_user(plugin_id: str) -> dict[str, Any] | None:
    custom_widgets = await asyncio.to_thread(db.list_custom_widgets)
    custom = next((w for w in custom_widgets if w["id"] == plugin_id), None)
    if custom and custom.get("owner_user_id"):
        user = await asyncio.to_thread(db.get_user, custom["owner_user_id"])
        if user:
            return user

    users = await asyncio.to_thread(db.list_users)
    if not users:
        return None
    admin_user = next((u for u in users if u.get("role") == "admin"), users[0])
    return admin_user


class AIInsightsPlugin(Plugin):
    id = "ai-insights"
    name = "AI Insights"
    refresh_interval_seconds = 300
    supports_run_now = True
    default_settings = {
        "title": "AI Insights",
        "prompt": "Write a short, friendly good-morning update for the household.",
        "cron": "0 8 * * *",
        "topics": [],
        "language": DEFAULT_LOCALE,
    }

    @property
    def prompt(self) -> str:
        return self.config["settings"]["prompt"]

    @property
    def cron(self) -> str:
        return self.config["settings"]["cron"]

    @property
    def language(self) -> str:
        # The locale to generate this widget's AI text in — distinct from
        # `self.locale` (the requesting user's UI locale, irrelevant here
        # since the scheduled job has no requesting user).
        return self.config["settings"].get("language", DEFAULT_LOCALE)

    @property
    def topics(self) -> list[str]:
        # Empty list means "no restriction" — the model gets every plugin's
        # tools, same as before this setting existed.
        return self.config["settings"].get("topics", [])

    def validate_settings(self, payload: dict[str, Any]) -> None:
        # A bad cron would otherwise be saved and then fail when the job is
        # rescheduled (and again on every startup).
        if "cron" in payload:
            cron = payload["cron"]
            if not isinstance(cron, str):
                raise ValueError("cron must be a string like '0 8 * * *'")
            try:
                CronTrigger.from_crontab(cron)
            except ValueError as exc:
                raise ValueError(f"Invalid cron expression '{cron}': {exc}") from exc

    def jobs(self) -> list[JobSpec]:
        return [
            JobSpec(
                id=f"ai-widget:{self.id}",
                func=self.run_now,
                trigger=CronTrigger.from_crontab(self.cron),
            )
        ]

    def needs_reschedule(self, changed_keys: set[str]) -> bool:
        return "cron" in changed_keys

    async def run_now(self) -> None:
        try:
            system_prompt = None
            if self.language != DEFAULT_LOCALE:
                language_name = LANGUAGE_NAMES.get(self.language, self.language)
                system_prompt = f"Respond in {language_name}."
            user = await _resolve_ai_widget_user(self.id)
            result = await assistant.ask(
                self.prompt,
                system_prompt=system_prompt,
                user=user,
                allowed_widget_ids=self.topics or None,
            )
            await asyncio.to_thread(db.record_ai_run, self.id, {"text": result.text})
            logger.info("AI widget '%s' ran successfully", self.id)
        except Exception:
            logger.exception("AI widget '%s' failed to run", self.id)

    async def get_summary(self) -> dict[str, Any]:
        latest = await asyncio.to_thread(db.latest_ai_run, self.id)
        if latest is None:
            return {
                "title": self.config["settings"].get("title", self.name),
                "text": t("ai_insights.summary.no_briefing", self.locale),
                "ran_at": None,
            }
        return {"title": self.config["settings"].get("title", self.name), **latest}

    async def get_detail(self) -> dict[str, Any]:
        summary = await self.get_summary()
        return {
            **summary,
            "history": await asyncio.to_thread(db.ai_run_history, self.id),
            "prompt": self.prompt,
            "cron": self.cron,
            "topics": self.topics,
            "language": self.language,
        }
