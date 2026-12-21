from __future__ import annotations

import httpcore
import httpx
import pytest

from app import net_guard


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "::1", "169.254.169.254", "fe80::1", "224.0.0.1", "0.0.0.0", "::ffff:127.0.0.1", "240.0.0.1"],
)
def test_blocked_ips(address):
    assert net_guard.is_blocked_ip(address)


@pytest.mark.parametrize("address", ["192.168.1.10", "10.0.0.5", "172.16.0.1", "93.184.216.34", "fd00::1"])
def test_lan_and_public_ips_are_allowed(address):
    assert not net_guard.is_blocked_ip(address)


@pytest.mark.parametrize("host", ["127.0.0.1", "169.254.169.254", "::1", "224.0.0.1"])
def test_is_blocked_address_blocks_loopback_link_local_and_multicast(host):
    assert net_guard.is_blocked_address(host) is True


@pytest.mark.parametrize("host", ["192.168.1.5", "10.0.0.5", "172.16.0.5"])
def test_is_blocked_address_leaves_private_lan_ranges_unblocked(host):
    # Tilora already trusts LAN IPs for other integrations (Pi-hole,
    # Jellyfin, HDHomeRun, etc), so RFC1918 ranges are deliberately not
    # blocked - only cloud-metadata/loopback/link-local/multicast targets are.
    assert net_guard.is_blocked_address(host) is False


@pytest.mark.parametrize(
    ("url", "allowed"),
    [
        ("http://192.168.1.5/feed.xml", True),
        ("https://10.0.0.5/", True),
        ("http://127.0.0.1/", False),
        ("http://169.254.169.254/latest/meta-data/", False),
        ("ftp://192.168.1.5/", False),
        ("http:///nohost", False),
    ],
)
async def test_is_allowed_url(url, allowed):
    assert await net_guard.is_allowed_url(url) is allowed


async def test_guarded_backend_refuses_a_host_that_resolves_to_a_blocked_address(monkeypatch):
    # Even when the up-front check passed (e.g. DNS changed since), the
    # connection itself is refused.
    monkeypatch.setattr(net_guard, "_resolve", lambda host, port: ["127.0.0.1"])

    async with httpx.AsyncClient(transport=net_guard.guarded_transport()) as client:
        with pytest.raises(httpx.ConnectError, match="not an allowed address"):
            await client.get("http://rebind.test/")


async def test_guarded_backend_connects_to_the_checked_address(monkeypatch):
    connected: list[tuple[str, int]] = []

    async def fake_connect(self, host, port, **kwargs):
        connected.append((host, port))
        raise httpcore.ConnectError("stop here")

    monkeypatch.setattr(net_guard, "_resolve", lambda host, port: ["192.168.1.10", "192.168.1.11"])
    monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", fake_connect)

    async with httpx.AsyncClient(transport=net_guard.guarded_transport()) as client:
        with pytest.raises(httpx.ConnectError):
            await client.get("http://nas.test:5000/")

    assert connected == [("192.168.1.10", 5000)]
