"""Shared entry point for running a prompt through the tool-calling loop.

Both the scheduled AI widgets (`app.scheduler.run_ai_widget`) and the ad-hoc
voice/text assistant (`POST /api/assistant/ask`) need the same MCP + local
tool wiring — this is the one place that assembles it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.ai.mcp_client import MCPToolSource, load_mcp_server_configs
from app.ai.provider import AIProvider, PromptResult
from app.ai.tile_tools import GET_TILE_DATA_TOOL, LIST_TILES_TOOL, get_tile_tools
from app.ai.tools import ToolBridge
from app.ai.web_tools import get_web_tools
from app.config import effective_settings, resolve_timezone
from app.plugins.base import registry
from app.plugins.scoping import scoped_plugin
from app.storage.db import get_user_preferences

_TILE_TOOLS_PROMPT = (
    f"You can read every tile on the user's dashboard: call {LIST_TILES_TOOL} to see which tiles exist, "
    f"then {GET_TILE_DATA_TOOL} with a widget_id (detail=true for the full data). Use these tools to look "
    "up anything about the dashboard before saying information is unavailable."
)

# The AI Insights tile and detail page render answers as GitHub-flavoured
# markdown (see frontend/src/lib/markdown.ts). The speech route opts out.
_MARKDOWN_PROMPT = (
    "Format your answer in GitHub-flavoured Markdown: short headings (##), bullet lists, **bold** for key "
    "values, and tables for comparisons. Do not wrap the whole answer in a code block."
)


_WEB_TOOLS_PROMPT = (
    "You can search the internet: call web_search for current events or anything outside the dashboard, "
    "then web_fetch to read a result's page. Use them before saying information is unavailable."
)


async def _build_system_prompt(
    system_prompt: str | None = None,
    user: dict[str, Any] | None = None,
    markdown: bool = True,
    web_search: bool = False,
) -> str:
    settings = await effective_settings()
    agent_name = (settings.get("ai_agent_name") or "").strip() or "Tilora"
    tz_name = settings.get("timezone") or "UTC"
    tz = resolve_timezone(tz_name)
    now = datetime.now(tz)
    now_str = now.strftime("%A, %B %d, %Y, %I:%M %p")
    parts = [
        f"You are {agent_name}, a helpful AI assistant for the Tilora smart dashboard.",
        f"Current date and time: {now_str} ({tz_name}).",
        _TILE_TOOLS_PROMPT,
    ]
    if web_search:
        parts.append(_WEB_TOOLS_PROMPT)
    if markdown:
        parts.append(_MARKDOWN_PROMPT)
    if user is not None:
        location = get_user_preferences(user["id"]).get("location")
        if location:
            parts.append(
                f"The user's location is {location['display_name']} "
                f"(latitude {location['latitude']}, longitude {location['longitude']})."
            )
    if system_prompt:
        parts.append(system_prompt)
    return "\n\n".join(parts)


async def ask(
    text: str,
    system_prompt: str | None = None,
    user: dict[str, Any] | None = None,
    allowed_widget_ids: list[str] | None = None,
    markdown: bool = True,
) -> PromptResult:
    # MCP servers (if any are configured) are connected fresh for each call
    # and torn down afterwards — tools from local plugins and MCP servers are
    # merged into one bridge, so the model can't tell (or needs to care)
    # where a given tool came from.
    async with MCPToolSource(load_mcp_server_configs()) as mcp_source:
        all_plugins = registry.all()
        plugins = all_plugins
        if allowed_widget_ids is not None:
            plugins = [plugin for plugin in plugins if plugin.id in allowed_widget_ids]
        # user is only available for the interactive voice/text route
        # (POST /api/assistant/ask) — the scheduled AI-insights job has no
        # request context, so it keeps reading each plugin's base/shared
        # settings, same as before. When present, resolve each plugin's
        # personal-scope settings the same way the dashboard tile
        # does, so voice sees the same data the user configured (e.g. which
        # calendars to show), not the registry singleton's base config.
        if user is not None:
            plugins = [await scoped_plugin(plugin, user) for plugin in plugins]

        settings = await effective_settings()
        searxng_url = settings.get("searxng_url")
        # Web search is offered whenever SearXNG is configured. Topics (an AI
        # Insights tile's checked tiles, or the voice router's pick) only
        # narrow which plugin tools are sent, not whether the model can
        # reach the internet.
        web_tools = get_web_tools(searxng_url)

        # requires_admin tools (e.g. Wake-on-LAN) are only reachable from an
        # admin's interactive session or the scheduled AI-insights job (no
        # interactive user at all, already admin-configured) — never from a
        # non-admin household member's chat.
        is_admin_context = user is None or user.get("role") == "admin"
        tools = (
            [
                tool
                for plugin in plugins
                for tool in plugin.get_ai_tools()
                if is_admin_context or not tool.requires_admin
            ]
            + await get_tile_tools(all_plugins, user)
            + await mcp_source.tools()
            + web_tools
        )
        provider = AIProvider(ToolBridge(tools), model=settings["ai_model"])
        full_system_prompt = await _build_system_prompt(
            system_prompt, user=user, markdown=markdown, web_search=bool(web_tools)
        )
        return await provider.run_prompt(text, system_prompt=full_system_prompt)
