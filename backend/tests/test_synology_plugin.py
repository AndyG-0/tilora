from __future__ import annotations

import httpx
import respx

from app.plugins.synology.plugin import SynologyPlugin

CONNECTED_SETTINGS = {
    "host": "syno.local",
    "port": 5000,
    "use_https": False,
    "username": "admin",
    "password": "secret",
}

AUTH_OK = {"success": True, "data": {"sid": "sid1"}}

STORAGE_RESPONSE = {
    "success": True,
    "data": {
        "volumes": [
            {"id": "volume_1", "desc": "Volume 1", "status": "normal", "size": {"total": "1000", "used": "250"}},
            {"id": "volume_2", "desc": "Volume 2", "status": "warning", "size": {"total": "2000", "used": "1800"}},
        ]
    },
}

SYSTEM_INFO_RESPONSE = {
    "success": True,
    "data": {"model": "DS920+", "up_time": "12:34:56", "temperature": 42},
}


def make_plugin(**settings) -> SynologyPlugin:
    return SynologyPlugin({"id": "synology", "settings": {**SynologyPlugin.default_settings, **settings}})


async def test_get_summary_when_not_configured():
    plugin = make_plugin(host="")

    summary = await plugin.get_summary()

    assert summary["connected"] is False
    assert summary["volumes"] == []
    assert summary["has_password"] is False


async def test_get_summary_masks_password():
    plugin = make_plugin(**CONNECTED_SETTINGS)

    summary = await plugin.get_summary()

    assert "password" not in summary
    assert summary["has_password"] is True


@respx.mock
async def test_get_summary_when_connected_reports_volumes():
    respx.get("http://syno.local:5000/webapi/auth.cgi").mock(return_value=httpx.Response(200, json=AUTH_OK))
    respx.get("http://syno.local:5000/webapi/entry.cgi").mock(return_value=httpx.Response(200, json=STORAGE_RESPONSE))
    plugin = make_plugin(**CONNECTED_SETTINGS)

    summary = await plugin.get_summary()

    assert summary["connected"] is True
    assert summary["volumes"] == [
        {"name": "Volume 1", "used_percent": 25.0, "status": "normal", "used_bytes": 250, "total_bytes": 1000},
        {"name": "Volume 2", "used_percent": 90.0, "status": "warning", "used_bytes": 1800, "total_bytes": 2000},
    ]


@respx.mock
async def test_get_summary_surfaces_error_without_raising():
    respx.get("http://syno.local:5000/webapi/auth.cgi").mock(side_effect=httpx.ConnectError("refused"))
    plugin = make_plugin(**CONNECTED_SETTINGS)

    summary = await plugin.get_summary()

    assert summary["connected"] is True
    assert "error" in summary
    assert summary["volumes"] == []


async def test_get_detail_when_not_configured():
    plugin = make_plugin(host="")

    detail = await plugin.get_detail()

    assert detail["connected"] is False
    assert detail["volumes"] == []
    assert detail["model"] is None
    assert detail["uptime"] is None
    assert detail["temperature_celsius"] is None


@respx.mock
async def test_get_detail_when_connected_reports_volumes_and_system_info():
    respx.get("http://syno.local:5000/webapi/auth.cgi").mock(return_value=httpx.Response(200, json=AUTH_OK))
    entry_route = respx.get("http://syno.local:5000/webapi/entry.cgi").mock(
        side_effect=[
            # get_detail fetches storage once (shared with get_summary via
            # _volumes()) then the system-info call.
            httpx.Response(200, json=STORAGE_RESPONSE),
            httpx.Response(200, json=SYSTEM_INFO_RESPONSE),
        ]
    )
    plugin = make_plugin(**CONNECTED_SETTINGS)

    detail = await plugin.get_detail()

    assert detail["connected"] is True
    assert detail["volumes"] == [
        {"name": "Volume 1", "total_bytes": 1000, "used_bytes": 250, "used_percent": 25.0, "status": "normal"},
        {"name": "Volume 2", "total_bytes": 2000, "used_bytes": 1800, "used_percent": 90.0, "status": "warning"},
    ]
    assert detail["model"] == "DS920+"
    assert detail["uptime"] == "12:34:56"
    assert detail["temperature_celsius"] == 42
    # Regression: get_detail() must share the one storage fetch with
    # get_summary() rather than redundantly re-fetching it.
    assert entry_route.call_count == 2


@respx.mock
async def test_get_detail_surfaces_storage_error_without_raising():
    respx.get("http://syno.local:5000/webapi/auth.cgi").mock(side_effect=httpx.ConnectError("refused"))
    plugin = make_plugin(**CONNECTED_SETTINGS)

    detail = await plugin.get_detail()

    assert detail["connected"] is True
    assert "error" in detail
    assert detail["volumes"] == []
    assert detail["model"] is None


@respx.mock
async def test_get_detail_surfaces_system_info_error_without_raising():
    respx.get("http://syno.local:5000/webapi/auth.cgi").mock(return_value=httpx.Response(200, json=AUTH_OK))
    respx.get("http://syno.local:5000/webapi/entry.cgi").mock(
        side_effect=[
            httpx.Response(200, json=STORAGE_RESPONSE),
            httpx.ConnectError("refused"),
        ]
    )
    plugin = make_plugin(**CONNECTED_SETTINGS)

    detail = await plugin.get_detail()

    assert detail["connected"] is True
    assert "error" in detail
    assert detail["volumes"] == [
        {"name": "Volume 1", "total_bytes": 1000, "used_bytes": 250, "used_percent": 25.0, "status": "normal"},
        {"name": "Volume 2", "total_bytes": 2000, "used_bytes": 1800, "used_percent": 90.0, "status": "warning"},
    ]
    assert detail["model"] is None


async def test_get_ai_tools_returns_storage_status_tool():
    plugin = make_plugin(host="")

    tools = plugin.get_ai_tools()

    assert len(tools) == 1
    assert tools[0].name == "get_synology_storage_status"
    result = await tools[0].handler()
    assert result["connected"] is False


FULL_STORAGE_RESPONSE = {
    "success": True,
    "data": {
        **STORAGE_RESPONSE["data"],
        "disks": [
            {
                "id": "sata1",
                "name": "Drive 1",
                "model": "WD80EFAX ",
                "status": "normal",
                "smart_status": "normal",
                "temp": 38,
            },
            {
                "id": "sata2",
                "name": "Drive 2",
                "model": "WD80EFAX",
                "status": "normal",
                "smart_status": "normal",
                "temp": 41,
            },
            {
                "id": "sata3",
                "name": "Drive 3",
                "model": "WD80EFAX",
                "status": "crashed",
                "smart_status": "failing",
                "temp": 0,
            },
        ],
        "storagePools": [
            {"id": "reuse_1", "desc": "Storage Pool 1", "device_type": "shr_with_1_disk_protect", "status": "normal"}
        ],
    },
}

UTILIZATION_RESPONSE = {
    "success": True,
    "data": {
        "cpu": {"user_load": 7, "system_load": 3, "other_load": 1},
        "memory": {"real_usage": 42},
        "network": [{"device": "total", "rx": 125000, "tx": 64000}, {"device": "eth0", "rx": 125000, "tx": 64000}],
    },
}


def _route_by_api(responses: dict[str, httpx.Response]):
    def handler(request: httpx.Request) -> httpx.Response:
        api = httpx.QueryParams(request.url.query).get("api")
        return responses.get(api, httpx.Response(200, json={"success": False, "error": {"code": 105}}))

    return handler


@respx.mock
async def test_get_summary_includes_disks_utilization_and_system_info():
    respx.get("http://syno.local:5000/webapi/auth.cgi").mock(return_value=httpx.Response(200, json=AUTH_OK))
    respx.get("http://syno.local:5000/webapi/query.cgi").mock(return_value=httpx.Response(500))
    respx.get("http://syno.local:5000/webapi/entry.cgi").mock(
        side_effect=_route_by_api(
            {
                "SYNO.Storage.CGI.Storage": httpx.Response(200, json=FULL_STORAGE_RESPONSE),
                "SYNO.Core.System.Utilization": httpx.Response(200, json=UTILIZATION_RESPONSE),
                "SYNO.Core.System": httpx.Response(200, json=SYSTEM_INFO_RESPONSE),
            }
        )
    )
    plugin = make_plugin(**CONNECTED_SETTINGS)

    summary = await plugin.get_summary()

    assert summary["disk_count"] == 3
    assert summary["disks_ok"] == 2
    assert summary["max_disk_temp_celsius"] == 41
    assert summary["cpu_percent"] == 11.0
    assert summary["mem_percent"] == 42.0
    assert summary["net_rx_bps"] == 125000
    assert summary["net_tx_bps"] == 64000
    assert summary["model"] == "DS920+"
    assert summary["temperature_celsius"] == 42


@respx.mock
async def test_get_summary_keeps_volumes_when_utilization_is_denied():
    respx.get("http://syno.local:5000/webapi/auth.cgi").mock(return_value=httpx.Response(200, json=AUTH_OK))
    respx.get("http://syno.local:5000/webapi/query.cgi").mock(return_value=httpx.Response(500))
    respx.get("http://syno.local:5000/webapi/entry.cgi").mock(
        side_effect=_route_by_api({"SYNO.Storage.CGI.Storage": httpx.Response(200, json=FULL_STORAGE_RESPONSE)})
    )
    plugin = make_plugin(**CONNECTED_SETTINGS)

    summary = await plugin.get_summary()

    assert "error" not in summary
    assert len(summary["volumes"]) == 2
    assert summary["cpu_percent"] is None
    assert summary["model"] is None


@respx.mock
async def test_get_detail_includes_disks_and_pools():
    respx.get("http://syno.local:5000/webapi/auth.cgi").mock(return_value=httpx.Response(200, json=AUTH_OK))
    respx.get("http://syno.local:5000/webapi/query.cgi").mock(return_value=httpx.Response(500))
    respx.get("http://syno.local:5000/webapi/entry.cgi").mock(
        side_effect=_route_by_api(
            {
                "SYNO.Storage.CGI.Storage": httpx.Response(200, json=FULL_STORAGE_RESPONSE),
                "SYNO.Core.System": httpx.Response(200, json=SYSTEM_INFO_RESPONSE),
            }
        )
    )
    plugin = make_plugin(**CONNECTED_SETTINGS)

    detail = await plugin.get_detail()

    assert [d["model"] for d in detail["disks"]] == ["WD80EFAX", "WD80EFAX", "WD80EFAX"]
    assert detail["disks"][2]["temperature_celsius"] is None
    assert detail["pools"] == [{"name": "Storage Pool 1", "raid_type": "shr_with_1_disk_protect", "status": "normal"}]
