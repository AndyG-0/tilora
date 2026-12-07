from __future__ import annotations

import httpcore
import httpx
import pytest
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import bookmarks
from app.auth import get_current_user

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
ICO = b"\x00\x00\x01\x00" + b"0" * 32


@pytest.fixture
def client(monkeypatch):
    # Test hostnames don't resolve; the address guard is covered by its own tests.
    monkeypatch.setattr(bookmarks, "_is_blocked_address", lambda host: host == "blocked.test")
    app = FastAPI()
    app.include_router(bookmarks.router)
    app.dependency_overrides[get_current_user] = lambda: {"id": "user-1", "name": "Alice", "role": "member"}
    return TestClient(app)


def test_icon_candidates_prefer_declared_icons_then_favicon_ico():
    html = """<html><head>
        <link rel="stylesheet" href="/site.css">
        <link rel="apple-touch-icon" href="/apple.png">
        <link rel="shortcut icon" href="static/fav.png">
    </head></html>"""

    assert bookmarks.icon_candidates(html, "https://example.test/app/") == [
        "https://example.test/app/static/fav.png",
        "https://example.test/apple.png",
        "https://example.test/favicon.ico",
    ]


def test_icon_candidates_ignore_non_http_hrefs():
    html = '<link rel="icon" href="data:image/png;base64,AAAA">'

    assert bookmarks.icon_candidates(html, "https://example.test/") == ["https://example.test/favicon.ico"]


@respx.mock
def test_icon_uses_the_pages_declared_icon(client):
    respx.get("https://example.test/").mock(
        return_value=httpx.Response(
            200, html='<link rel="icon" href="/img/logo.png">', headers={"content-type": "text/html"}
        )
    )
    respx.get("https://example.test/img/logo.png").mock(
        return_value=httpx.Response(200, content=PNG, headers={"content-type": "image/png"})
    )

    response = client.get("/api/bookmarks/icon", params={"url": "https://example.test/"})

    assert response.status_code == 200
    assert response.content == PNG
    assert response.headers["content-type"] == "image/png"
    assert "max-age" in response.headers["cache-control"]
    assert "sandbox" in response.headers["content-security-policy"]


@respx.mock
def test_icon_falls_back_to_favicon_ico_and_sniffs_octet_stream(client):
    respx.get("http://nas.test:5000/").mock(return_value=httpx.Response(200, html="<html></html>"))
    respx.get("http://nas.test:5000/favicon.ico").mock(
        return_value=httpx.Response(200, content=ICO, headers={"content-type": "application/octet-stream"})
    )

    response = client.get("/api/bookmarks/icon", params={"url": "http://nas.test:5000/"})

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/x-icon"


@respx.mock
def test_icon_404s_when_nothing_is_an_image_and_caches_the_miss(client):
    page = respx.get("https://noicon.test/").mock(return_value=httpx.Response(200, html="<html></html>"))
    respx.get("https://noicon.test/favicon.ico").mock(
        return_value=httpx.Response(200, html="<html>not found page</html>")
    )

    assert client.get("/api/bookmarks/icon", params={"url": "https://noicon.test/"}).status_code == 404
    assert client.get("/api/bookmarks/icon", params={"url": "https://noicon.test/other"}).status_code == 404
    assert page.call_count == 1


@respx.mock
def test_icon_does_not_follow_redirects_to_blocked_addresses(client):
    respx.get("https://example.test/").mock(
        return_value=httpx.Response(302, headers={"location": "http://blocked.test/secret"})
    )
    respx.get("https://example.test/favicon.ico").mock(
        return_value=httpx.Response(302, headers={"location": "http://blocked.test/favicon.ico"})
    )
    blocked = respx.get(url__startswith="http://blocked.test/").mock(
        return_value=httpx.Response(200, content=PNG, headers={"content-type": "image/png"})
    )

    response = client.get("/api/bookmarks/icon", params={"url": "https://example.test/"})

    assert response.status_code == 404
    assert not blocked.called


@pytest.mark.parametrize("url", ["ftp://example.test/", "javascript:alert(1)", "http://blocked.test/"])
def test_icon_rejects_non_http_and_blocked_urls(client, url):
    assert client.get("/api/bookmarks/icon", params={"url": url}).status_code == 400


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "::1", "169.254.169.254", "fe80::1", "224.0.0.1", "0.0.0.0", "::ffff:127.0.0.1", "240.0.0.1"],
)
def test_blocked_ips(address):
    assert bookmarks._is_blocked_ip(address)


@pytest.mark.parametrize("address", ["192.168.1.10", "10.0.0.5", "172.16.0.1", "93.184.216.34", "fd00::1"])
def test_lan_and_public_ips_are_allowed(address):
    assert not bookmarks._is_blocked_ip(address)


async def test_guarded_backend_refuses_a_host_that_resolves_to_a_blocked_address(monkeypatch):
    # Even when the up-front check passed (e.g. DNS changed since), the
    # connection itself is refused.
    monkeypatch.setattr(bookmarks, "_resolve", lambda host, port: ["127.0.0.1"])

    async with httpx.AsyncClient(transport=bookmarks._guarded_transport()) as client:
        with pytest.raises(httpx.ConnectError, match="not an allowed address"):
            await client.get("http://rebind.test/")


async def test_guarded_backend_connects_to_the_checked_address(monkeypatch):
    connected: list[tuple[str, int]] = []

    async def fake_connect(self, host, port, **kwargs):
        connected.append((host, port))
        raise httpcore.ConnectError("stop here")

    monkeypatch.setattr(bookmarks, "_resolve", lambda host, port: ["192.168.1.10", "192.168.1.11"])
    monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", fake_connect)

    async with httpx.AsyncClient(transport=bookmarks._guarded_transport()) as client:
        with pytest.raises(httpx.ConnectError):
            await client.get("http://nas.test:5000/")

    assert connected == [("192.168.1.10", 5000)]
