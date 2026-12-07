"""Goodreads plugin: shows books from a public Goodreads shelf.

Tries Goodreads' public shelf RSS export first
(`https://www.goodreads.com/review/list_rss/<user_id>?shelf=<shelf>`), which
carries book fields (`book_image_url`, `author_name`, ratings, dates) as
unnamespaced custom tags that `feedparser` exposes as extra entry attributes.

Goodreads has been switching that export off (it now 404s even for public
profiles), and shelf pages need a sign-in. For the currently-reading shelf
the plugin falls back to the "Currently Reading" box on the public profile
page (`/user/show/<user_id>`), which still lists title, author and cover.
Other shelves have no public source left, so the tile says so rather than
showing an empty shelf.
"""

from __future__ import annotations

import logging
import re
from html.parser import HTMLParser
from typing import Any, ClassVar
from urllib.parse import urljoin

import feedparser
import httpx

from app.plugins.base import Plugin

logger = logging.getLogger(__name__)

_SUMMARY_ITEM_COUNT = 5
_DETAIL_ITEM_COUNT = 20
_USER_AGENT = "Mozilla/5.0 (compatible; Tilora Goodreads shelf reader)"


def _error_fields(error: str | None) -> dict[str, str]:
    return {"error": error, "error_code": "upstream_error"} if error else {}


class _CurrentlyReadingParser(HTMLParser):
    """Reads the books out of a profile page's `#currentlyReadingReviews` box."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.books: list[dict[str, str]] = []
        self._depth = 0  # div nesting inside the box; 0 = outside it
        self._capture: str | None = None  # "title" / "author" while inside that link
        self._pending_image = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        if self._depth == 0:
            if tag == "div" and values.get("id") == "currentlyReadingReviews":
                self._depth = 1
            return
        if tag == "div":
            self._depth += 1
        elif tag == "img":
            # The cover comes just before its title link.
            self._pending_image = values.get("src", "")
        elif tag == "a":
            classes = values.get("class", "").split()
            if "bookTitle" in classes:
                link = values.get("href", "")
                self.books.append({"title": "", "link": link, "book_image_url": self._pending_image, "author_name": ""})
                self._pending_image = ""
                self._capture = "title"
            elif "authorName" in classes and self.books and not self.books[-1]["author_name"]:
                self._capture = "author"

    def handle_endtag(self, tag: str) -> None:
        if self._depth == 0:
            return
        if tag == "a":
            self._capture = None
        elif tag == "div":
            self._depth -= 1

    def handle_data(self, data: str) -> None:
        if self._capture and self.books:
            key = "title" if self._capture == "title" else "author_name"
            self.books[-1][key] += data


def parse_currently_reading(html: str, page_url: str) -> list[dict[str, Any]] | None:
    """Books in a Goodreads profile's "Currently Reading" box, or None if the
    page has no such box."""
    if 'id="currentlyReadingReviews"' not in html:
        return None
    parser = _CurrentlyReadingParser()
    try:
        parser.feed(html)
    except Exception:  # malformed markup: keep what was parsed
        logger.debug("Could not fully parse Goodreads profile %s", page_url, exc_info=True)
    return [
        {
            "title": " ".join(book["title"].split()),
            "link": urljoin(page_url, book["link"]),
            "book_image_url": book["book_image_url"],
            "author_name": " ".join(book["author_name"].split()),
            "isbn": "",
            "average_rating": "",
            "user_rating": "",
            "user_date_added": "",
            "user_read_at": "",
        }
        for book in parser.books
        if book["title"].strip()
    ]


class GoodreadsPlugin(Plugin):
    id = "goodreads"
    name = "Goodreads"
    refresh_interval_seconds = 3600
    # Which shelf/user this reads is a personal choice, not a household-wide
    # one — see CONTRIBUTING.md's settings tiers.
    settings_scope = "personal"
    default_settings: ClassVar[dict[str, Any]] = {
        "user_id": "",
        "shelf": "currently-reading",
    }
    # A single grid row is too short to show a readable book list without
    # scrolling — start taller, same reasoning as the RSS plugin.
    default_layout: ClassVar[dict[str, int]] = {"colSpan": 1, "rowSpan": 2}

    @property
    def user_id(self) -> str:
        return self.config["settings"].get("user_id", "")

    @property
    def shelf(self) -> str:
        return self.config["settings"].get("shelf", "currently-reading")

    @property
    def _is_configured(self) -> bool:
        return bool(self.user_id.strip())

    def validate_settings(self, payload: dict[str, Any]) -> None:
        if "user_id" in payload:
            user_id = str(payload["user_id"]).strip()
            if user_id and ("@" in user_id or not re.match(r"^\d+", user_id)):
                raise ValueError(
                    "Goodreads user ID must be numeric (e.g. 12345678 from your profile URL), not an email or username"
                )
        if "shelf" in payload:
            shelf = str(payload["shelf"]).strip()
            if not shelf:
                raise ValueError("Goodreads shelf name cannot be empty")

    async def _fetch_books(self) -> tuple[list[dict[str, Any]], str | None]:
        """The shelf's books, plus an error message when none could be read."""
        if not self._is_configured:
            return [], None

        user_id = self.user_id.strip()
        try:
            async with httpx.AsyncClient(
                timeout=10, follow_redirects=True, headers={"User-Agent": _USER_AGENT}
            ) as client:
                try:
                    return await self._fetch_rss(client, user_id), None
                except httpx.HTTPError as exc:
                    rss_error = exc
                # Goodreads has been retiring the shelf RSS export (it 404s
                # even for public profiles). The public profile page still
                # lists what someone is currently reading, so fall back to it
                # for that shelf.
                if self.shelf == "currently-reading":
                    books = await self._fetch_profile_currently_reading(client, user_id)
                    if books is not None:
                        return books, None
        except httpx.HTTPError as exc:
            rss_error = exc

        # A bad user_id or a Goodreads-side hiccup shouldn't 500 the whole
        # widget: that would also lock the settings editor behind the same
        # failing fetch (the editor lives in the detail view it crashes).
        logger.warning(
            "Could not fetch Goodreads shelf for widget '%s' (user_id=%r, shelf=%r): %s",
            self.id,
            self.user_id,
            self.shelf,
            rss_error,
        )
        status = rss_error.response.status_code if isinstance(rss_error, httpx.HTTPStatusError) else None
        if status == 404:
            if self.shelf == "currently-reading":
                return [], (
                    "Goodreads didn't return this profile's books. Check the user ID and that the profile is public."
                )
            return [], (
                f"Goodreads no longer serves the '{self.shelf}' shelf publicly. Only the "
                "currently-reading shelf can still be read, from the public profile page."
            )
        return [], f"Could not reach Goodreads: {rss_error}"

    async def _fetch_rss(self, client: httpx.AsyncClient, user_id: str) -> list[dict[str, Any]]:
        response = await client.get(
            f"https://www.goodreads.com/review/list_rss/{user_id}", params={"shelf": self.shelf}
        )
        response.raise_for_status()
        parsed = feedparser.parse(response.content)
        return [
            {
                "title": entry.get("title", ""),
                "link": entry.get("link", ""),
                "book_image_url": entry.get("book_image_url", ""),
                "author_name": entry.get("author_name", ""),
                "isbn": entry.get("isbn", ""),
                "average_rating": entry.get("average_rating", ""),
                "user_rating": entry.get("user_rating", ""),
                "user_date_added": entry.get("user_date_added", ""),
                "user_read_at": entry.get("user_read_at", ""),
            }
            for entry in parsed.entries
        ]

    async def _fetch_profile_currently_reading(
        self, client: httpx.AsyncClient, user_id: str
    ) -> list[dict[str, Any]] | None:
        """Books from the profile page's "Currently Reading" box, or None if
        the page couldn't be loaded or has no such box (private profile)."""
        try:
            response = await client.get(f"https://www.goodreads.com/user/show/{user_id}")
            response.raise_for_status()
        except httpx.HTTPError as exc:
            logger.debug("Could not load Goodreads profile %r: %s", user_id, exc)
            return None
        if "/user/sign_in" in str(response.url):
            return None
        return parse_currently_reading(response.text, str(response.url))

    async def get_summary(self) -> dict[str, Any]:
        configured = self._is_configured
        if not configured:
            return {
                "configured": False,
                "shelf": self.shelf,
                "books": [],
            }
        books, error = await self._fetch_books()
        items = [
            {k: v for k, v in b.items() if k in ("title", "link", "book_image_url", "author_name")}
            for b in books[:_SUMMARY_ITEM_COUNT]
        ]
        return {
            "configured": True,
            "shelf": self.shelf,
            "books": items,
            **_error_fields(error),
        }

    async def get_detail(self) -> dict[str, Any]:
        configured = self._is_configured
        books, error = await self._fetch_books() if configured else ([], None)
        return {
            "configured": configured,
            "shelf": self.shelf,
            "user_id": self.user_id,
            "books": books[:_DETAIL_ITEM_COUNT],
            **_error_fields(error),
        }
