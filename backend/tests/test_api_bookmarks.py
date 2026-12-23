from __future__ import annotations

import httpcore
import httpx
import pytest
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import bookmarks
from app.auth import get_current_user
from app.integrations import safe_http

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
ICO = b"\x00\x00\x01\x00" + b"0" * 32


@pytest.fixture
def client(monkeypatch):
    # Test hostnames don't resolve; the address guard is covered by its own tests.
    monkeypatch.setattr(safe_http, "is_blocked_address", lambda host, **_: host == "blocked.test")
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


async def test_icon_fetch_refuses_a_host_that_resolves_to_loopback_at_connect_time(monkeypatch):
    # Even when the up-front check passed (e.g. DNS changed since), the
    # connection itself is refused by the guarded transport.
    connected: list[str] = []

    async def fake_connect(self, host, port, **kwargs):
        connected.append(host)
        raise httpcore.ConnectError("stop here")

    monkeypatch.setattr(safe_http, "is_blocked_address", lambda host, **_: False)
    monkeypatch.setattr(safe_http, "resolve", lambda host, port: ["127.0.0.1"])
    monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", fake_connect)

    assert await bookmarks.fetch_icon("http://rebind.test/") is None
    assert connected == []


async def test_icon_fetch_still_reaches_lan_addresses(monkeypatch):
    connected: list[str] = []

    async def fake_connect(self, host, port, **kwargs):
        connected.append(host)
        raise httpcore.ConnectError("stop here")

    monkeypatch.setattr(safe_http, "is_blocked_address", lambda host, **_: False)
    monkeypatch.setattr(safe_http, "resolve", lambda host, port: ["192.168.1.10"])
    monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", fake_connect)

    assert await bookmarks.fetch_icon("http://nas.test/") is None
    assert connected and set(connected) == {"192.168.1.10"}
