from __future__ import annotations

import httpcore
import httpx
import pytest

from app.integrations import safe_http

ALWAYS_BLOCKED = [
    "127.0.0.1",
    "::1",
    "169.254.169.254",
    "fe80::1",
    "224.0.0.1",
    "0.0.0.0",
    "::ffff:127.0.0.1",
    "::ffff:169.254.169.254",
    "240.0.0.1",
]
PRIVATE = ["192.168.1.10", "10.0.0.5", "172.16.0.1", "100.64.0.1", "fd00::1", "::ffff:10.0.0.5"]
PUBLIC = ["93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946"]


@pytest.mark.parametrize("address", ALWAYS_BLOCKED)
@pytest.mark.parametrize("allow_private", [True, False])
def test_blocked_ips(address, allow_private):
    assert safe_http.is_blocked_ip(address, allow_private=allow_private)


@pytest.mark.parametrize("address", PRIVATE + PUBLIC)
def test_lan_and_public_ips_are_allowed_by_default(address):
    assert not safe_http.is_blocked_ip(address)


@pytest.mark.parametrize("address", PRIVATE)
def test_private_ips_are_blocked_when_not_allowed(address):
    assert safe_http.is_blocked_ip(address, allow_private=False)


@pytest.mark.parametrize("address", PUBLIC)
def test_public_ips_are_allowed_when_private_is_not(address):
    assert not safe_http.is_blocked_ip(address, allow_private=False)


async def test_guarded_backend_refuses_a_host_that_resolves_to_a_blocked_address(monkeypatch):
    monkeypatch.setattr(safe_http, "resolve", lambda host, port: ["127.0.0.1"])

    async with httpx.AsyncClient(transport=safe_http.guarded_transport()) as client:
        with pytest.raises(httpx.ConnectError, match="not an allowed address"):
            await client.get("http://rebind.test/")


async def test_guarded_backend_refuses_if_any_resolved_address_is_blocked(monkeypatch):
    monkeypatch.setattr(safe_http, "resolve", lambda host, port: ["93.184.216.34", "169.254.169.254"])

    async with httpx.AsyncClient(transport=safe_http.guarded_transport()) as client:
        with pytest.raises(httpx.ConnectError, match="not an allowed address"):
            await client.get("http://mixed.test/")


async def test_guarded_backend_refuses_private_when_not_allowed(monkeypatch):
    monkeypatch.setattr(safe_http, "resolve", lambda host, port: ["192.168.1.10"])

    async with httpx.AsyncClient(transport=safe_http.guarded_transport(allow_private=False)) as client:
        with pytest.raises(httpx.ConnectError, match="not an allowed address"):
            await client.get("http://nas.test/")


async def test_guarded_backend_connects_to_the_checked_address(monkeypatch):
    connected: list[tuple[str, int]] = []

    async def fake_connect(self, host, port, **kwargs):
        connected.append((host, port))
        raise httpcore.ConnectError("stop here")

    monkeypatch.setattr(safe_http, "resolve", lambda host, port: ["192.168.1.10", "192.168.1.11"])
    monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", fake_connect)

    async with httpx.AsyncClient(transport=safe_http.guarded_transport()) as client:
        with pytest.raises(httpx.ConnectError):
            await client.get("http://nas.test:5000/")

    assert connected == [("192.168.1.10", 5000)]


@pytest.mark.parametrize("host", ["127.0.0.1", "169.254.169.254", "::1", "224.0.0.1"])
def test_is_blocked_address_blocks_loopback_link_local_and_multicast(host):
    assert safe_http.is_blocked_address(host) is True


@pytest.mark.parametrize("host", ["192.168.1.5", "10.0.0.5", "172.16.0.5"])
def test_is_blocked_address_leaves_lan_unblocked_by_default(host):
    assert safe_http.is_blocked_address(host) is False
    assert safe_http.is_blocked_address(host, allow_private=False) is True


def test_is_blocked_address_does_not_block_an_unresolvable_host(monkeypatch):
    def fail(host, port):
        raise OSError("no such host")

    monkeypatch.setattr(safe_http, "resolve", fail)
    assert safe_http.is_blocked_address("nowhere.test") is False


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
    assert await safe_http.is_allowed_url(url) is allowed
