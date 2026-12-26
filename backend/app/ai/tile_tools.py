"""Generic AI tools that expose every dashboard tile's data.

Plugin-specific tools (``Plugin.get_ai_tools``) are hand-picked and mostly
summary-level, and many tile types define none at all -- so on its own the
model can't see most of what's on the dashboard. These two tools close that
gap for every tile without per-plugin work:

- ``list_tiles`` -- what tiles exist (id, type, display name).
- ``get_tile_data`` -- a tile's summary, or its full detail payload: the same
  data the dashboard tile / detail page shows, through the same cache.

They cover every tile the user can see, whatever topics an AI Insights
widget is limited to: topics only narrow the plugin-specific tools offered
(to keep the tool list small), not what the model is able to look at.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from app.plugins.base import Plugin, ToolDef

logger = logging.getLogger(__name__)

# Some detail payloads are large (e.g. a full leaderboard or photo index).
# Past this many characters of JSON the result is cut to a preview, so one
# tile can't blow out the model's context window.
MAX_TILE_DATA_CHARS = 12_000

LIST_TILES_TOOL = "list_tiles"
GET_TILE_DATA_TOOL = "get_tile_data"


def _visible_widget_ids(user: dict[str, Any] | None) -> set[str]:
    # Imported lazily: app.api.widgets imports every plugin, including
    # AIInsightsPlugin, which imports app.ai.assistant, which imports this
    # module.
    from app.api.widgets import _widget_is_visible
    from app.config import list_widget_configs, load_dashboard_config
    from app.storage.db import hidden_widget_ids

    config = load_dashboard_config()
    widgets = [w for w in list_widget_configs(config) if w.get("enabled", True)]
    if user is None:
        return {w["id"] for w in widgets}
    hidden = hidden_widget_ids(user["id"])
    return {w["id"] for w in widgets if _widget_is_visible(w, user["id"], hidden)}


async def _fetch(kind: str, plugin: Plugin, user: dict[str, Any] | None) -> Any:
    from app.api.widgets import _cache_key, _timed_call, _user_locale, cache_ttl
    from app.plugins.scoping import scoped_plugin
    from app.storage.cache import cache

    if user is None:
        call = plugin.get_summary() if kind == "summary" else plugin.get_detail()
        return await _timed_call(kind, plugin, call)

    locale = await _user_locale(user["id"])
    cache_key = _cache_key(kind, plugin, user, locale)
    cached = cache.get(cache_key)
    if cached is not None:
        return cached
    scoped = await scoped_plugin(plugin, user, locale)
    call = scoped.get_summary() if kind == "summary" else scoped.get_detail()
    data = await _timed_call(kind, plugin, call)
    cache.set(cache_key, data, cache_ttl(plugin, data))
    return data


def _truncate(data: Any) -> Any:
    try:
        text = json.dumps(data, default=str)
    except TypeError, ValueError:
        text = str(data)
    if len(text) <= MAX_TILE_DATA_CHARS:
        return data
    return {
        "truncated": True,
        "note": "Data was too large and has been cut off; the preview below is partial JSON.",
        "preview": text[:MAX_TILE_DATA_CHARS],
    }


async def get_tile_tools(plugins: list[Plugin], user: dict[str, Any] | None) -> list[ToolDef]:
    """Build list_tiles/get_tile_data over ``plugins`` (the unscoped registry
    instances) limited to the widgets ``user`` can see."""
    from app.plugins.naming import display_names

    visible_ids = await asyncio.to_thread(_visible_widget_ids, user)
    tiles = {plugin.id: plugin for plugin in plugins if plugin.id in visible_ids}
    names = await asyncio.to_thread(display_names, list(tiles.values()))

    async def list_tiles() -> list[dict[str, str]]:
        return [
            {"widget_id": plugin.id, "kind": plugin.name, "name": names.get(plugin.id, plugin.id)}
            for plugin in tiles.values()
        ]

    async def get_tile_data(widget_id: str, detail: bool = False) -> Any:
        plugin = tiles.get(widget_id)
        if plugin is None:
            return {"error": f"No tile with widget_id '{widget_id}'. Call {LIST_TILES_TOOL} for valid ids."}
        data = await _fetch("detail" if detail else "summary", plugin, user)
        return {"widget_id": widget_id, "name": names.get(widget_id, widget_id), "data": _truncate(data)}

    return [
        ToolDef(
            name=LIST_TILES_TOOL,
            description=(
                "List every tile on the user's Tilora dashboard (widget_id, kind, name). "
                f"Use it to discover what data is available, then call {GET_TILE_DATA_TOOL}."
            ),
            parameters={"type": "object", "properties": {}},
            handler=list_tiles,
        ),
        ToolDef(
            name=GET_TILE_DATA_TOOL,
            description=(
                "Get the current data shown on a dashboard tile. detail=false returns the tile's "
                "summary (what the tile itself shows); detail=true returns the full detail-page data "
                "(longer lists, history, extra fields). Works for every tile type."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "widget_id": {"type": "string", "description": f"A widget_id from {LIST_TILES_TOOL}."},
                    "detail": {
                        "type": "boolean",
                        "description": "true for the full detail data, false (default) for the tile summary.",
                    },
                },
                "required": ["widget_id"],
            },
            handler=get_tile_data,
        ),
    ]
