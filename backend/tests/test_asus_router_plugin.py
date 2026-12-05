from __future__ import annotations

from dataclasses import dataclass, field

import asyncssh
import pytest

from app.plugins.asus_router.plugin import AsusRouterPlugin

CONNECTED_SETTINGS = {
    "host": "router.local",
    "ssh_port": 22,
    "username": "admin",
    "password": "secret",
}


@dataclass
class _FakeCompletedProcess:
    stdout: str


@dataclass
class _FakeConnection:
    stdout: str = ""
    run_error: Exception | None = None
    run_calls: int = field(default=0, init=False)

    async def run(self, command: str, check: bool = False):
        self.run_calls += 1
        if self.run_error is not None:
            raise self.run_error
        return _FakeCompletedProcess(stdout=self.stdout)

    def close(self) -> None:
        pass

    def is_closed(self) -> bool:
        return False

    async def wait_closed(self) -> None:
        pass


def _fake_connect(*, stdout: str = "", connect_error: Exception | None = None):
    connection = _FakeConnection(stdout=stdout)

    async def fake_connect(host, *, port, username, password, known_hosts):
        if connect_error is not None:
            raise connect_error
        return connection

    fake_connect.connection = connection
    return fake_connect


def _build_output(
    *,
    wan_state: str = "2",
    wan_ip: str = "203.0.113.5",
    wan_ifname: str = "eth0",
    productid: str = "RT-AX88U",
    online_client: bool = True,
) -> str:
    netdev_lines = [
        "  lo: 100 1 0 0 0 0 0 0 100 1 0 0 0 0 0 0",
        "eth0: 1024 10 0 0 0 0 0 0 512 5 0 0 0 0 0 0",
    ]
    leases_lines = ["1700000000 aa:bb:cc:dd:ee:ff 192.168.1.10 Laptop 01:aa:bb:cc:dd:ee:ff"]
    arp_flag = "0x2" if online_client else "0x0"
    arp_lines = [
        "IP address       HW type     Flags       HW address            Mask     Device",
        f"192.168.1.10     0x1         {arp_flag}         aa:bb:cc:dd:ee:ff     *        br0",
    ]
    sections = [
        ("WAN_STATE", [wan_state]),
        ("WAN_IP", [wan_ip]),
        ("WAN_IFNAME", [wan_ifname]),
        ("PRODUCTID", [productid]),
        ("NETDEV", netdev_lines),
        ("LEASES", leases_lines),
        ("ARP", arp_lines),
    ]
    lines: list[str] = []
    for name, section_lines in sections:
        lines.append(f"@@{name}@@")
        lines.extend(section_lines)
    return "\n".join(lines)


def make_plugin(**settings) -> AsusRouterPlugin:
    return AsusRouterPlugin({"id": "asus_router", "settings": {**AsusRouterPlugin.default_settings, **settings}})


async def test_get_summary_when_not_configured():
    plugin = make_plugin(host="")

    summary = await plugin.get_summary()

    assert summary["connected"] is False
    assert summary["wan_connected"] is False
    assert summary["client_count"] == 0
    assert summary["has_password"] is False


async def test_get_summary_masks_password():
    plugin = make_plugin(**CONNECTED_SETTINGS)

    summary = await plugin.get_summary()

    assert "password" not in summary
    assert summary["has_password"] is True


async def test_get_summary_when_connected_reports_wan_and_client_count(monkeypatch):
    monkeypatch.setattr(asyncssh, "connect", _fake_connect(stdout=_build_output()))
    plugin = make_plugin(**CONNECTED_SETTINGS)

    summary = await plugin.get_summary()

    assert summary["connected"] is True
    assert summary["wan_connected"] is True
    assert summary["client_count"] == 1


async def test_get_summary_surfaces_error_without_raising(monkeypatch):
    monkeypatch.setattr(asyncssh, "connect", _fake_connect(connect_error=OSError("refused")))
    plugin = make_plugin(**CONNECTED_SETTINGS)

    summary = await plugin.get_summary()

    assert summary["connected"] is True
    assert "error" in summary
    assert summary["client_count"] == 0


async def test_get_detail_when_not_configured():
    plugin = make_plugin(host="")

    detail = await plugin.get_detail()

    assert detail["connected"] is False
    assert detail["clients"] == []
    assert detail["wan_ip"] is None
    assert detail["rx_bytes"] == 0
    assert detail["tx_bytes"] == 0


async def test_get_detail_when_connected_reports_clients_and_traffic(monkeypatch):
    fake = _fake_connect(stdout=_build_output())
    monkeypatch.setattr(asyncssh, "connect", fake)
    plugin = make_plugin(**CONNECTED_SETTINGS)

    detail = await plugin.get_detail()

    assert detail["connected"] is True
    assert detail["wan_ip"] == "203.0.113.5"
    assert len(detail["clients"]) == 1
    assert detail["clients"][0]["name"] == "Laptop"
    assert detail["clients"][0]["ip"] == "192.168.1.10"
    assert detail["clients"][0]["online"] is True
    assert "connection_type" in detail["clients"][0]
    assert detail["rx_bytes"] == 1024
    assert detail["tx_bytes"] == 512
    # get_detail's wan+clients+traffic reads all land within the same
    # short-lived status cache window, so they share a single SSH round trip.
    assert fake.connection.run_calls == 1


async def test_get_detail_surfaces_wan_error_without_raising(monkeypatch):
    monkeypatch.setattr(asyncssh, "connect", _fake_connect(connect_error=OSError("refused")))
    plugin = make_plugin(**CONNECTED_SETTINGS)

    detail = await plugin.get_detail()

    assert detail["connected"] is True
    assert "error" in detail
    assert detail["clients"] == []
    assert detail["wan_ip"] is None


async def test_get_ai_tools_returns_status_and_client_tools():
    plugin = make_plugin(host="")

    tools = plugin.get_ai_tools()

    assert len(tools) == 3
    tool_names = [t.name for t in tools]
    assert "get_asus_router_status" in tool_names
    assert "get_asus_router_clients" in tool_names
    assert "asus_router_wake_on_lan" in tool_names
    result = await tools[0].handler()
    assert result["connected"] is False


def test_refresh_interval_seconds_defaults_to_60():
    plugin = make_plugin()

    assert plugin.refresh_interval_seconds == 60


def test_refresh_interval_seconds_honors_poll_interval_setting():
    plugin = make_plugin(poll_interval_seconds=120)

    assert plugin.refresh_interval_seconds == 120


def test_refresh_interval_seconds_is_floored_at_minimum():
    plugin = make_plugin(poll_interval_seconds=5)

    assert plugin.refresh_interval_seconds == 20


def test_refresh_interval_seconds_falls_back_to_default_on_bad_value():
    plugin = make_plugin(poll_interval_seconds="not-a-number")

    assert plugin.refresh_interval_seconds == 60


def test_validate_settings_rejects_non_numeric_poll_interval():
    plugin = make_plugin()

    with pytest.raises(ValueError, match="poll_interval_seconds"):
        plugin.validate_settings({"poll_interval_seconds": "soon"})


def test_validate_settings_rejects_poll_interval_below_minimum():
    plugin = make_plugin()

    with pytest.raises(ValueError, match="at least 20"):
        plugin.validate_settings({"poll_interval_seconds": 5})


def test_validate_settings_accepts_valid_poll_interval():
    plugin = make_plugin()

    plugin.validate_settings({"poll_interval_seconds": 90})


async def test_get_summary_includes_poll_interval_seconds():
    plugin = make_plugin(host="", poll_interval_seconds=90)

    summary = await plugin.get_summary()

    assert summary["poll_interval_seconds"] == 90


async def test_get_summary_includes_breakdown_and_system_stats(monkeypatch):
    output = (
        _build_output() + "\n@@LOADAVG@@\n0.50 0.40 0.30 1/99 123\n@@UPTIME@@\n7200.5 1.0\n@@FIRMWARE@@\n3.0.0.4|388|"
    )
    monkeypatch.setattr(asyncssh, "connect", _fake_connect(stdout=output))
    plugin = make_plugin(**CONNECTED_SETTINGS)

    summary = await plugin.get_summary()

    assert summary["wan_ip"] == "203.0.113.5"
    assert summary["model"] == "RT-AX88U"
    assert summary["wired_count"] + summary["wireless_count"] <= summary["client_count"]
    assert summary["load_1m"] == 0.5
    assert summary["uptime_seconds"] == 7200
    assert summary["firmware"] == "3.0.0.4.388"
    assert summary["mem_percent"] is None


def test_client_breakdown_groups_wireless_by_band():
    clients = [
        {"connection_type": "wired"},
        {"connection_type": "wireless", "wireless_band": "5GHz"},
        {"connection_type": "wireless", "wireless_band": "2.4GHz"},
        {"connection_type": "wireless", "wireless_band": "5GHz"},
        {"connection_type": "wireless", "wireless_band": "wireless"},
        {"connection_type": "unknown"},
    ]

    breakdown = AsusRouterPlugin._client_breakdown(clients)

    assert breakdown == {
        "wired_count": 1,
        "wireless_count": 4,
        "bands": [{"band": "2.4GHz", "count": 1}, {"band": "5GHz", "count": 2}, {"band": "other", "count": 1}],
    }
