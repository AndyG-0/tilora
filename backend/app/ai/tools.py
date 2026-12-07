"""Bridges plugin-exposed ToolDefs to the LLM function-calling schema.

This is the seam where real MCP support gets added later (see TODO.md):
`ToolDef` is a plain, provider-agnostic dict-shaped definition, so a future
`ToolBridge` could source tools from an MCP client instead of local plugin
instances without changing how `AIProvider` consumes them.
"""

from __future__ import annotations

import dataclasses
import logging
from typing import Any

from app.plugins.base import ToolDef

logger = logging.getLogger(__name__)


def _dedupe(tools: list[ToolDef]) -> dict[str, ToolDef]:
    # Several plugins expose fixed tool names (e.g. get_pihole_summary), so two
    # widgets of one type would otherwise silently overwrite each other and
    # only the last stays reachable. Keep both: later ones get a _2, _3 suffix.
    by_name: dict[str, ToolDef] = {}
    for tool in tools:
        name = tool.name
        suffix = 2
        while name in by_name:
            name = f"{tool.name}_{suffix}"
            suffix += 1
        if name != tool.name:
            logger.info("AI tool name '%s' is used more than once; exposing a duplicate as '%s'", tool.name, name)
            tool = dataclasses.replace(tool, name=name)
        by_name[name] = tool
    return by_name


class ToolBridge:
    def __init__(self, tools: list[ToolDef]):
        self._tools = _dedupe(tools)
        # Set by the most recent successful call to an is_navigation tool.
        # Read once by AIProvider.run_prompt after the loop ends. A later
        # *failed* navigation call (or one returning a malformed payload)
        # clears it rather than leaving a stale destination from an earlier
        # unrelated success; a later *successful* one overwrites it -- "last
        # navigation wins" if the model calls more than one.
        self.navigation_action: dict[str, Any] | None = None

    def schemas(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                },
            }
            for tool in self._tools.values()
        ]

    async def call(self, name: str, args: dict[str, Any]) -> Any:
        tool = self._tools.get(name)
        if tool is None:
            return {"error": f"Unknown tool '{name}'"}
        try:
            result = await tool.handler(**args)
        except Exception as exc:
            # Surfaced to the model as a tool result instead of raised, so one
            # flaky handler (e.g. a transient network error) doesn't 500 the
            # whole response — the model can explain the failure instead.
            result = {"error": str(exc)}
        if tool.is_navigation:
            self.navigation_action = result if isinstance(result, dict) and "widget_id" in result else None
        return result
