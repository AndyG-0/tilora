"""Favicon lookup for the Bookmarks widget.

`GET /api/bookmarks/icon?url=<bookmark url>` returns the icon image for a
bookmarked site: the page's own `<link rel="icon">` (or apple-touch-icon)
if it declares one, otherwise `/favicon.ico` at its origin. The backend
fetches it so the browser doesn't have to hotlink each site (many block
that, and an http LAN service's icon can't load on an https dashboard), and
nothing goes through a third-party favicon service.

Only image responses are ever passed back, fetches are size- and
time-capped, and addresses that are never a legitimate site (loopback,
link-local / cloud metadata, multicast, reserved) are refused, the same
rule RSS feed URLs follow. LAN addresses stay reachable on purpose: a
bookmark to a NAS or router is the common case. The address rule is
enforced where the socket is opened (`app.integrations.safe_http`), against the
exact IP connected to, so a hostname can't pass the check and then resolve
somewhere else (DNS rebinding), and every redirect hop goes through it too.
A site with no usable icon gets a 404, and the frontend shows its generic
icon.
"""

from __future__ import annotations

import asyncio
import logging
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.api.rss import _is_blocked_address
from app.auth import get_current_user
from app.integrations import safe_http
from app.storage.cache import cache

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/bookmarks", tags=["bookmarks"], dependencies=[Depends(get_current_user)])

_TIMEOUT = httpx.Timeout(5)
_MAX_REDIRECTS = 3
_MAX_PAGE_BYTES = 512 * 1024
_MAX_ICON_BYTES = 256 * 1024
_ICON_CACHE_TTL_SECONDS = 7 * 24 * 60 * 60
_MISS_CACHE_TTL_SECONDS = 6 * 60 * 60
_USER_AGENT = "Mozilla/5.0 (compatible; Tilora bookmarks favicon fetcher)"

# Preferred first. "icon" also matches "shortcut icon".
_REL_PRIORITY = ("icon", "apple-touch-icon", "apple-touch-icon-precomposed")


class _IconLinkParser(HTMLParser):
    """Collects `<link rel=... href=...>` icon candidates from a page's HTML."""

    def __init__(self) -> None:
        super().__init__()
        self.candidates: list[tuple[int, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "link":
            return
        values = {name: value or "" for name, value in attrs}
        href = values.get("href", "").strip()
        if not href:
            return
        rels = values.get("rel", "").lower().split()
        for priority, rel in enumerate(_REL_PRIORITY):
            if rel in rels:
                self.candidates.append((priority, href))
                return


def icon_candidates(html: str, page_url: str) -> list[str]:
    """Icon URLs declared by a page, best first, then `/favicon.ico`."""
    parser = _IconLinkParser()
    try:
        parser.feed(html)
    except Exception:  # malformed markup: use whatever was parsed so far
        logger.debug("Could not fully parse %s for icons", page_url, exc_info=True)
    ordered = [urljoin(page_url, href) for _, href in sorted(parser.candidates, key=lambda c: c[0])]
    ordered.append(urljoin(page_url, "/favicon.ico"))
    return [url for url in dict.fromkeys(ordered) if urlsplit(url).scheme in ("http", "https")]


async def _is_allowed(url: str) -> bool:
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    return not await asyncio.to_thread(_is_blocked_address, parsed.hostname)


async def _get(client: httpx.AsyncClient, url: str, max_bytes: int) -> tuple[httpx.Response, bytes] | None:
    """GET following redirects (each hop re-checked), reading at most max_bytes."""
    current = url
    for _ in range(_MAX_REDIRECTS + 1):
        if not await _is_allowed(current):
            return None
        async with client.stream("GET", current) as response:
            if response.is_redirect and response.next_request is not None:
                current = str(response.next_request.url)
                continue
            if response.status_code >= 400:
                return None
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body) > max_bytes:
                    if max_bytes == _MAX_ICON_BYTES:
                        return None  # an icon that large isn't one
                    break  # a page: the <head> is in what we have
            return response, bytes(body)
    return None


def _is_image(response: httpx.Response, body: bytes) -> bool:
    content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type.startswith("image/"):
        return True
    # Some servers send .ico files as octet-stream; accept the ICO/PNG magic.
    return body[:4] in (b"\x00\x00\x01\x00", b"\x89PNG")


def _content_type(response: httpx.Response, body: bytes) -> str:
    content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type.startswith("image/"):
        return content_type
    return "image/png" if body[:4] == b"\x89PNG" else "image/x-icon"


async def fetch_icon(url: str) -> tuple[bytes, str] | None:
    """The icon for the site at `url`, or None if it has no usable one."""
    # An explicit transport also means no environment proxy can route around
    # the guard.
    async with httpx.AsyncClient(
        transport=safe_http.guarded_transport(),
        timeout=_TIMEOUT,
        follow_redirects=False,
        headers={"User-Agent": _USER_AGENT},
    ) as client:
        candidates: list[str]
        try:
            page = await _get(client, url, _MAX_PAGE_BYTES)
        except httpx.HTTPError as exc:
            logger.debug("Could not load %s for its icon: %s", url, exc)
            page = None
        if page is not None:
            response, body = page
            final_url = str(response.url)
            content_type = response.headers.get("content-type", "")
            html = body.decode(response.encoding or "utf-8", errors="replace") if "html" in content_type else ""
            candidates = icon_candidates(html, final_url)
        else:
            candidates = icon_candidates("", url)

        for candidate in candidates:
            try:
                result = await _get(client, candidate, _MAX_ICON_BYTES)
            except httpx.HTTPError:
                continue
            if result is None:
                continue
            response, body = result
            if body and _is_image(response, body):
                return body, _content_type(response, body)
    return None


@router.get("/icon")
async def bookmark_icon(url: str = Query(..., max_length=2048)) -> Response:
    if not await _is_allowed(url):
        raise HTTPException(status_code=400, detail="url must be an allowed http(s) URL")

    origin = urlsplit(url)
    cache_key = f"bookmark_icon:{origin.scheme}://{origin.netloc}"
    cached: Any = cache.get(cache_key)
    if cached is None:
        try:
            cached = await fetch_icon(url) or False
        except Exception:
            logger.warning("Bookmark icon lookup failed for %s", origin.netloc, exc_info=True)
            cached = False
        cache.set(cache_key, cached, _ICON_CACHE_TTL_SECONDS if cached else _MISS_CACHE_TTL_SECONDS)
    if not cached:
        raise HTTPException(status_code=404, detail="No icon found")
    body, content_type = cached
    return Response(
        content=body,
        media_type=content_type,
        headers={
            "Cache-Control": "private, max-age=604800",
            "X-Content-Type-Options": "nosniff",
            # An SVG icon opened directly must not run script on our origin.
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
        },
    )
