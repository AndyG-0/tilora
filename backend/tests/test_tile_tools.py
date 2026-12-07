from __future__ import annotations

from typing import Any

import pytest

from app import config
from app.ai import tile_tools
from app.ai.tile_tools import GET_TILE_DATA_TOOL, LIST_TILES_TOOL, get_tile_tools
from app.ai.tools import ToolBridge
from app.plugins.base import Plugin, ToolDef, registry
from app.storage.db import hide_widget


class FakePlugin(Plugin):
    id = "fake"
    name = "Fake"

    def __init__(self, config: dict[str, Any], detail: Any = None):
        super().__init__(config)
        self._detail = detail if detail is not None else {"rows": [1, 2, 3]}

    async def get_summary(self) -> dict[str, Any]:
        return {"value": f"summary of {self.id}"}

    async def get_detail(self) -> Any:
        return self._detail


@pytest.fixture
def dashboard_yaml(tmp_path, monkeypatch):
    path = tmp_path / "dashboard.yaml"
    layout = "    layout: {col: 1, row: 1, colSpan: 1, rowSpan: 1}\n"
    path.write_text(
        "widgets:\n"
        + "  - id: alpha\n    type: fake\n"
        + layout
        + "  - id: beta\n    type: fake\n"
        + layout
        + "  - id: switched_off\n    type: fake\n    enabled: false\n"
        + layout
    )
    monkeypatch.setattr(config, "DASHBOARD_CONFIG_PATH", path)
    return path


def _register(*ids: str, detail: Any = None) -> list[Plugin]:
    plugins = [FakePlugin({"id": widget_id, "settings": {}}, detail=detail) for widget_id in ids]
    for plugin in plugins:
        registry.register(plugin)
    return plugins


def _tools(tools: list[ToolDef]) -> dict[str, ToolDef]:
    return {tool.name: tool for tool in tools}


async def test_list_tiles_covers_enabled_widgets_without_their_own_tools(tmp_db, dashboard_yaml):
    plugins = _register("alpha", "beta", "switched_off")

    tools = _tools(await get_tile_tools(plugins, user=None))
    tiles = await tools[LIST_TILES_TOOL].handler()

    assert sorted(tile["widget_id"] for tile in tiles) == ["alpha", "beta"]
    assert all(tile["kind"] == "Fake" for tile in tiles)


async def test_get_tile_data_returns_summary_and_detail(tmp_db, dashboard_yaml):
    plugins = _register("alpha", "beta")
    tools = _tools(await get_tile_tools(plugins, user=None))

    summary = await tools[GET_TILE_DATA_TOOL].handler(widget_id="alpha")
    detail = await tools[GET_TILE_DATA_TOOL].handler(widget_id="beta", detail=True)

    assert summary["data"] == {"value": "summary of alpha"}
    assert detail["data"] == {"rows": [1, 2, 3]}


async def test_get_tile_data_rejects_unknown_and_hidden_tiles(tmp_db, dashboard_yaml):
    plugins = _register("alpha", "beta")
    user = {"id": "user-1", "role": "member"}
    hide_widget(user["id"], "beta")

    tools = _tools(await get_tile_tools(plugins, user=user))

    assert [tile["widget_id"] for tile in await tools[LIST_TILES_TOOL].handler()] == ["alpha"]
    assert "error" in await tools[GET_TILE_DATA_TOOL].handler(widget_id="beta")
    assert "error" in await tools[GET_TILE_DATA_TOOL].handler(widget_id="nope")


async def test_get_tile_data_truncates_large_payloads(tmp_db, dashboard_yaml, monkeypatch):
    monkeypatch.setattr(tile_tools, "MAX_TILE_DATA_CHARS", 50)
    plugins = _register("alpha", detail={"rows": list(range(1000))})
    tools = _tools(await get_tile_tools(plugins, user=None))

    result = await tools[GET_TILE_DATA_TOOL].handler(widget_id="alpha", detail=True)

    assert result["data"]["truncated"] is True
    assert len(result["data"]["preview"]) == 50


async def test_tool_bridge_keeps_duplicate_tool_names_reachable():
    async def first() -> str:
        return "first"

    async def second() -> str:
        return "second"

    params = {"type": "object", "properties": {}}
    bridge = ToolBridge(
        [
            ToolDef(name="get_status", description="a", parameters=params, handler=first),
            ToolDef(name="get_status", description="b", parameters=params, handler=second),
        ]
    )

    names = [schema["function"]["name"] for schema in bridge.schemas()]
    assert names == ["get_status", "get_status_2"]
    assert await bridge.call("get_status", {}) == "first"
    assert await bridge.call("get_status_2", {}) == "second"
