"""APScheduler wiring: registers each widget's background jobs.

Which jobs a widget has is up to its plugin (see `Plugin.jobs()`); this
module only adds and removes them, so a new plugin with background work
needs no changes here.
"""

from __future__ import annotations

import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.plugins.base import Plugin, registry
from app.plugins.photos.indexer import index_photos
from app.plugins.photos.plugin import PhotosPlugin
from app.storage.cache import cache

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()

# Cheap enough (one in-memory dict scan) that more frequent sweeping isn't
# warranted — this just bounds worst-case growth between the lazy,
# lookup-triggered eviction TTLCache.get() already does.
_CACHE_SWEEP_INTERVAL_MINUTES = 15


def sync_jobs(plugin: Plugin) -> None:
    """Registers (or replaces, by job id) every job `plugin.jobs()` declares.

    Called for every widget at startup, when a widget is added from the UI,
    and after a settings change its plugin says needs a reschedule.
    """
    for spec in plugin.jobs():
        # Before scheduler.start(), add_job only queues the job, and
        # replace_existing isn't applied until start, so get_job() would
        # still return the old one. Removing it first replaces it either way.
        if scheduler.get_job(spec.id):
            scheduler.remove_job(spec.id)
        scheduler.add_job(spec.func, trigger=spec.trigger, id=spec.id, replace_existing=True, **spec.options)


def sync_all_jobs() -> None:
    for plugin in registry.all():
        try:
            sync_jobs(plugin)
        except Exception:
            logger.exception("Could not schedule jobs for widget '%s'; skipping", plugin.id)


def unschedule(plugin: Plugin) -> None:
    """Removes `plugin`'s jobs; a no-op for any job it doesn't currently have."""
    try:
        job_ids = [spec.id for spec in plugin.jobs()]
    except Exception:
        # A saved setting jobs() can't build a trigger from (e.g. a
        # non-numeric interval) must not block deleting the widget: fall back
        # to the jobs whose func is one of this plugin's own methods.
        logger.exception("Could not list jobs for widget '%s'; removing its jobs by owner", plugin.id)
        job_ids = [job.id for job in scheduler.get_jobs() if getattr(job.func, "__self__", None) is plugin]
    for job_id in job_ids:
        if scheduler.get_job(job_id):
            scheduler.remove_job(job_id)


def schedule_immediate_user_photo_index(plugin: PhotosPlugin, user_id: str) -> None:
    """One-off, right-now scan of a single user's icloud_private library —
    called right after that user connects/verifies their Apple ID (see
    app.api.icloud_auth), so their photos show up without waiting for the
    widget's shared recurring job (which fans out to every connected user,
    see index_photos) to next tick. No trigger means APScheduler runs it
    exactly once, immediately, then drops the job — nothing to unschedule
    later.
    """
    scheduler.add_job(
        index_photos,
        args=[plugin.with_settings(user_id=user_id)],
        id=f"photo-index:{plugin.id}:{user_id}",
        replace_existing=True,
    )


def run_cache_sweep() -> None:
    try:
        dropped = cache.sweep_expired()
        if dropped:
            logger.info("Cache sweep dropped %d expired entr%s", dropped, "y" if dropped == 1 else "ies")
    except Exception:
        logger.exception("Cache sweep failed")


def schedule_cache_sweep() -> None:
    scheduler.add_job(
        run_cache_sweep,
        trigger=IntervalTrigger(minutes=_CACHE_SWEEP_INTERVAL_MINUTES),
        id="cache-sweep",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
