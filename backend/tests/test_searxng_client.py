from __future__ import annotations

import httpcore
import httpx
import pytest
import respx

from app.integrations import safe_http, searxng_client


def test_extract_text_from_html():
    html = """
    <!DOCTYPE html>
    <html>
    <head>
        <title>Test Page</title>
        <script>var x = 123;</script>
        <style>body { color: red; }</style>
    </head>
    <body>
        <nav><a href="/home">Home</a></nav>
        <h1>Main Headline</h1>
        <p>This is the first paragraph with <a href="#">a link</a>.</p>
        <p>Second paragraph text.</p>
        <footer>Copyright 2026</footer>
    </body>
    </html>
    """
    text = searxng_client.extract_text_from_html(html)
    assert "var x = 123" not in text
    assert "body { color: red; }" not in text
    assert "Main Headline" in text
    assert "This is the first paragraph with a link." in text
    assert "Second paragraph text." in text


async def test_search_empty_query():
    results = await searxng_client.search("", "http://searxng.test")
    assert results == []


async def test_search_success(monkeypatch):
    searxng_response = {
        "query": "dallas cowboys",
        "results": [
            {
                "title": "Dallas Cowboys News",
                "url": "https://example.com/cowboys",
                "content": "Latest Dallas Cowboys scores and schedule.",
            },
            {
                "title": "NFL Standings",
                "url": "https://example.com/nfl",
                "content": "Full NFL standings and upcoming games.",
            },
        ],
    }

    async def fake_get(self, url, params=None, headers=None):
        assert "http://searxng.test/search" in url
        assert params["q"] == "dallas cowboys"
        assert params["format"] == "json"
        return httpx.Response(200, json=searxng_response, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)

    results = await searxng_client.search("dallas cowboys", "http://searxng.test/")
    assert len(results) == 2
    assert results[0]["title"] == "Dallas Cowboys News"
    assert results[0]["url"] == "https://example.com/cowboys"
    assert results[0]["snippet"] == "Latest Dallas Cowboys scores and schedule."


async def test_search_http_error(monkeypatch):
    async def fake_get(self, url, params=None, headers=None):
        return httpx.Response(500, text="Internal Error", request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)

    with pytest.raises(searxng_client.SearXNGError, match="HTTP 500"):
        await searxng_client.search("test", "http://searxng.test")


async def test_search_all_engines_blocked_raises(monkeypatch):
    # SearXNG answers 200 with no results when every engine is rate-limited/CAPTCHA'd.
    payload = {
        "results": [],
        "unresponsive_engines": [["brave", "too many requests"], ["duckduckgo", "CAPTCHA"]],
    }

    async def fake_get(self, url, params=None, headers=None):
        return httpx.Response(200, json=payload, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)

    with pytest.raises(searxng_client.SearXNGError, match=r"brave \(too many requests\), duckduckgo \(CAPTCHA\)"):
        await searxng_client.search("ai news", "http://searxng.test")


async def test_search_partial_engine_failure_returns_results(monkeypatch):
    payload = {
        "results": [{"title": "AI News", "url": "https://example.com/ai", "content": "x"}],
        "unresponsive_engines": [["qwant", "access denied"]],
    }

    async def fake_get(self, url, params=None, headers=None):
        return httpx.Response(200, json=payload, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)

    results = await searxng_client.search("ai news", "http://searxng.test")
    assert [r["url"] for r in results] == ["https://example.com/ai"]


async def test_search_empty_without_engine_failures_returns_empty(monkeypatch):
    async def fake_get(self, url, params=None, headers=None):
        return httpx.Response(200, json={"results": [], "unresponsive_engines": []}, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)

    assert await searxng_client.search("obscure", "http://searxng.test") == []


async def test_search_forwards_category_and_time_range(monkeypatch):
    seen: dict = {}

    async def fake_get(self, url, params=None, headers=None):
        seen.update(params)
        return httpx.Response(200, json={"results": []}, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)

    await searxng_client.search("ai", "http://searxng.test", category="News", time_range="week")
    assert seen["categories"] == "news"
    assert seen["time_range"] == "week"

    seen.clear()
    await searxng_client.search("ai", "http://searxng.test", time_range="decade")
    assert "categories" not in seen
    assert "time_range" not in seen


async def test_search_invalid_url_scheme():
    with pytest.raises(searxng_client.SearXNGError, match="Invalid SearXNG URL scheme"):
        await searxng_client.search("test", "searxng.test:8080")


async def test_fetch_page_invalid_url():
    res = await searxng_client.fetch_page("ftp://invalid.com")
    assert "error" in res
    assert "Invalid URL scheme" in res["error"]


@respx.mock
async def test_fetch_page_success_html():
    html_content = "<html><body><h1>Article</h1><p>Important news content.</p></body></html>"
    respx.get("https://example.com/news").mock(
        return_value=httpx.Response(200, text=html_content, headers={"content-type": "text/html; charset=utf-8"})
    )

    res = await searxng_client.fetch_page("https://example.com/news")
    assert res["url"] == "https://example.com/news"
    assert "Article" in res["content"]
    assert "Important news content." in res["content"]


@respx.mock
async def test_fetch_page_truncation():
    long_text = "word " * 1000
    respx.get("https://example.com/long").mock(
        return_value=httpx.Response(200, text=long_text, headers={"content-type": "text/plain"})
    )

    res = await searxng_client.fetch_page("https://example.com/long", max_chars=100)
    assert len(res["content"]) < 200
    assert "... [truncated to 100 characters]" in res["content"]


@respx.mock
async def test_fetch_page_follows_redirects():
    respx.get("https://example.com/old").mock(
        return_value=httpx.Response(301, headers={"location": "https://example.com/new"})
    )
    respx.get("https://example.com/new").mock(
        return_value=httpx.Response(200, text="moved here", headers={"content-type": "text/plain"})
    )

    res = await searxng_client.fetch_page("https://example.com/old")
    assert res["content"] == "moved here"


@respx.mock
async def test_fetch_page_refuses_redirect_to_non_http_scheme():
    respx.get("https://example.com/").mock(return_value=httpx.Response(302, headers={"location": "file:///etc/passwd"}))

    res = await searxng_client.fetch_page("https://example.com/")
    assert "content" not in res
    assert "not http" in res["error"]


@respx.mock
async def test_fetch_page_stops_after_too_many_redirects():
    respx.get("https://example.com/loop").mock(
        return_value=httpx.Response(302, headers={"location": "https://example.com/loop"})
    )

    res = await searxng_client.fetch_page("https://example.com/loop")
    assert res["error"] == "Too many redirects"


@respx.mock
async def test_fetch_page_reports_http_errors():
    respx.get("https://example.com/missing").mock(return_value=httpx.Response(404))

    res = await searxng_client.fetch_page("https://example.com/missing")
    assert res["error"] == "Web page returned HTTP 404"


@respx.mock
async def test_fetch_page_caps_bytes_read(monkeypatch):
    monkeypatch.setattr(searxng_client, "_MAX_FETCH_BYTES", 1000)
    respx.get("https://example.com/huge").mock(
        return_value=httpx.Response(200, content=b"a" * 50_000, headers={"content-type": "text/plain"})
    )

    res = await searxng_client.fetch_page("https://example.com/huge", max_chars=1_000_000)
    assert res["content"] == "a" * 1000


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "::1", "169.254.169.254", "fd00:ec2::254", "10.0.0.5", "192.168.1.1", "172.17.0.1", "0.0.0.0"],
)
async def test_fetch_page_never_connects_to_internal_addresses(monkeypatch, address):
    # The real guarded transport, with DNS and the socket layer faked: a host
    # resolving to loopback, metadata or LAN space is refused before any
    # connection is opened.
    connected: list[str] = []

    async def fake_connect(self, host, port, **kwargs):
        connected.append(host)
        raise httpcore.ConnectError("stop here")

    monkeypatch.setattr(safe_http, "resolve", lambda host, port: [address])
    monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", fake_connect)

    res = await searxng_client.fetch_page("http://internal.test/admin")
    assert "content" not in res
    assert "not an allowed address" in res["error"]
    assert connected == []


async def test_fetch_page_connects_to_public_addresses(monkeypatch):
    connected: list[tuple[str, int]] = []

    async def fake_connect(self, host, port, **kwargs):
        connected.append((host, port))
        raise httpcore.ConnectError("stop here")

    monkeypatch.setattr(safe_http, "resolve", lambda host, port: ["93.184.216.34"])
    monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", fake_connect)

    res = await searxng_client.fetch_page("http://example.com/")
    assert "error" in res
    assert connected == [("93.184.216.34", 80)]
