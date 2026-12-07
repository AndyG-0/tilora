from __future__ import annotations

import httpx
import respx

from app.plugins.goodreads.plugin import GoodreadsPlugin

SHELF_FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
<channel>
<title>listopia</title>
<item>
<title>Project Hail Mary by Andy Weir</title>
<link>https://www.goodreads.com/review/show/1</link>
<book_id>54493401</book_id>
<book_image_url>https://images.gr.example/hail-mary.jpg</book_image_url>
<author_name>Andy Weir</author_name>
<isbn>0593135202</isbn>
<user_rating>0</user_rating>
<user_read_at></user_read_at>
<user_date_added>Wed, 01 Jan 2026 12:00:00 -0800</user_date_added>
<average_rating>4.51</average_rating>
</item>
<item>
<title>Dune by Frank Herbert</title>
<link>https://www.goodreads.com/review/show/2</link>
<book_id>44767458</book_id>
<book_image_url>https://images.gr.example/dune.jpg</book_image_url>
<author_name>Frank Herbert</author_name>
<isbn>0441013597</isbn>
<user_rating>5</user_rating>
<user_read_at>Sun, 15 Feb 2026 12:00:00 -0800</user_read_at>
<user_date_added>Mon, 01 Dec 2025 12:00:00 -0800</user_date_added>
<average_rating>4.24</average_rating>
</item>
</channel>
</rss>
"""


def make_plugin(widget_id: str = "goodreads", **settings) -> GoodreadsPlugin:
    return GoodreadsPlugin({"id": widget_id, "settings": settings})


@respx.mock
async def test_get_summary_returns_books_with_covers_and_authors():
    respx.get("https://www.goodreads.com/review/list_rss/12345").mock(
        return_value=httpx.Response(200, content=SHELF_FEED)
    )
    plugin = make_plugin(user_id="12345", shelf="currently-reading")

    summary = await plugin.get_summary()

    assert summary["configured"] is True
    assert summary["shelf"] == "currently-reading"
    assert [book["title"] for book in summary["books"]] == [
        "Project Hail Mary by Andy Weir",
        "Dune by Frank Herbert",
    ]
    assert summary["books"][0]["book_image_url"] == "https://images.gr.example/hail-mary.jpg"
    assert summary["books"][0]["author_name"] == "Andy Weir"
    assert "isbn" not in summary["books"][0]


@respx.mock
async def test_get_summary_respects_item_count_limit():
    many_items = b"".join(
        f"""<item>
<title>Book {i}</title>
<link>https://www.goodreads.com/review/show/{i}</link>
<author_name>Author {i}</author_name>
</item>
""".encode()
        for i in range(10)
    )
    feed = b'<?xml version="1.0"?><rss version="2.0"><channel><title>shelf</title>' + many_items + b"</channel></rss>"
    respx.get("https://www.goodreads.com/review/list_rss/12345").mock(return_value=httpx.Response(200, content=feed))
    plugin = make_plugin(user_id="12345")

    summary = await plugin.get_summary()

    assert summary["configured"] is True
    assert len(summary["books"]) == 5


@respx.mock
async def test_get_detail_includes_ratings_and_dates():
    respx.get("https://www.goodreads.com/review/list_rss/12345").mock(
        return_value=httpx.Response(200, content=SHELF_FEED)
    )
    plugin = make_plugin(user_id="12345", shelf="read")

    detail = await plugin.get_detail()

    assert detail["configured"] is True
    assert detail["shelf"] == "read"
    assert detail["user_id"] == "12345"
    dune = detail["books"][1]
    assert dune["isbn"] == "0441013597"
    assert dune["average_rating"] == "4.24"
    assert dune["user_rating"] == "5"
    assert dune["user_date_added"] == "Mon, 01 Dec 2025 12:00:00 -0800"
    assert dune["user_read_at"] == "Sun, 15 Feb 2026 12:00:00 -0800"


async def test_get_summary_returns_no_books_when_user_id_not_configured():
    plugin = make_plugin()

    summary = await plugin.get_summary()

    assert summary["configured"] is False
    assert summary["books"] == []


async def test_get_detail_returns_no_books_when_user_id_not_configured():
    plugin = make_plugin()

    detail = await plugin.get_detail()

    assert detail["configured"] is False
    assert detail["books"] == []
    assert detail["user_id"] == ""


@respx.mock
async def test_shelf_query_param_is_sent_to_goodreads():
    route = respx.get("https://www.goodreads.com/review/list_rss/12345").mock(
        return_value=httpx.Response(200, content=SHELF_FEED)
    )
    plugin = make_plugin(user_id="12345", shelf="to-read")

    await plugin.get_summary()

    assert route.calls.last.request.url.params["shelf"] == "to-read"


def test_default_settings_start_with_currently_reading_shelf():
    assert GoodreadsPlugin.default_settings == {"user_id": "", "shelf": "currently-reading"}


def test_validate_settings_accepts_valid_numeric_and_slug_user_id():
    plugin = make_plugin()
    # Should not raise
    plugin.validate_settings({"user_id": "12345678", "shelf": "read"})
    plugin.validate_settings({"user_id": "12345678-jane-doe", "shelf": "currently-reading"})
    plugin.validate_settings({"user_id": ""})
    plugin.validate_settings({"user_id": "   "})


def test_validate_settings_rejects_email_and_invalid_username():
    import pytest

    plugin = make_plugin()
    with pytest.raises(ValueError, match="numeric"):
        plugin.validate_settings({"user_id": "andy.gilbreath@gmail.com"})

    with pytest.raises(ValueError, match="numeric"):
        plugin.validate_settings({"user_id": "jane_doe"})


def test_validate_settings_rejects_empty_shelf():
    import pytest

    plugin = make_plugin()
    with pytest.raises(ValueError, match="shelf"):
        plugin.validate_settings({"shelf": "  "})


PROFILE_HTML = """<html><body>
<div class="bigBoxContent containerWithHeaderContent" id="currentlyReadingReviews">
  <div class="Updates no_border">
    <div class="firstcol"><a href="/book/show/1-hail-mary">
      <img alt="" src="https://images.gr.example/hail-mary.jpg" /></a></div>
    <div class="secondcol"><div><a class="bookTitle" href="/book/show/1-hail-mary">Project Hail Mary</a></div>
      <div><span class="by">by</span> <a class="authorName" href="/author/show/1">Andy  Weir</a></div></div>
  </div>
  <div class="Updates">
    <div class="firstcol"><img src="https://images.gr.example/dune.jpg" /></div>
    <div><a class="bookTitle" href="/book/show/2-dune">Dune &amp; More</a></div>
    <div><a class="authorName" href="/author/show/2">Frank Herbert</a></div>
  </div>
</div>
<div><a class="bookTitle" href="/book/show/3-other">Not currently reading</a></div>
</body></html>"""


@respx.mock
async def test_currently_reading_falls_back_to_profile_page_when_rss_is_gone():
    respx.get("https://www.goodreads.com/review/list_rss/12345").mock(return_value=httpx.Response(404))
    respx.get("https://www.goodreads.com/user/show/12345").mock(
        return_value=httpx.Response(301, headers={"location": "https://www.goodreads.com/user/show/12345-reader"})
    )
    respx.get("https://www.goodreads.com/user/show/12345-reader").mock(
        return_value=httpx.Response(200, html=PROFILE_HTML)
    )
    plugin = make_plugin(user_id="12345", shelf="currently-reading")

    summary = await plugin.get_summary()

    assert "error" not in summary
    assert summary["books"] == [
        {
            "title": "Project Hail Mary",
            "link": "https://www.goodreads.com/book/show/1-hail-mary",
            "book_image_url": "https://images.gr.example/hail-mary.jpg",
            "author_name": "Andy Weir",
        },
        {
            "title": "Dune & More",
            "link": "https://www.goodreads.com/book/show/2-dune",
            "book_image_url": "https://images.gr.example/dune.jpg",
            "author_name": "Frank Herbert",
        },
    ]


@respx.mock
async def test_currently_reading_reports_error_when_profile_is_private():
    respx.get("https://www.goodreads.com/review/list_rss/12345").mock(return_value=httpx.Response(404))
    respx.get("https://www.goodreads.com/user/show/12345").mock(
        return_value=httpx.Response(302, headers={"location": "https://www.goodreads.com/user/sign_in"})
    )
    respx.get("https://www.goodreads.com/user/sign_in").mock(return_value=httpx.Response(200, html="<html></html>"))
    plugin = make_plugin(user_id="12345", shelf="currently-reading")

    summary = await plugin.get_summary()

    assert summary["books"] == []
    assert summary["error_code"] == "upstream_error"
    assert "public" in summary["error"]


@respx.mock
async def test_other_shelves_report_that_goodreads_no_longer_serves_them():
    respx.get("https://www.goodreads.com/review/list_rss/12345").mock(return_value=httpx.Response(404))
    profile = respx.get("https://www.goodreads.com/user/show/12345")
    plugin = make_plugin(user_id="12345", shelf="read")

    detail = await plugin.get_detail()

    assert detail["books"] == []
    assert "'read' shelf" in detail["error"]
    assert not profile.called


@respx.mock
async def test_network_failure_is_reported_not_raised():
    respx.get("https://www.goodreads.com/review/list_rss/12345").mock(side_effect=httpx.ConnectError("boom"))
    respx.get("https://www.goodreads.com/user/show/12345").mock(side_effect=httpx.ConnectError("boom"))
    plugin = make_plugin(user_id="12345", shelf="currently-reading")

    summary = await plugin.get_summary()

    assert summary["books"] == []
    assert summary["error"].startswith("Could not reach Goodreads")


@respx.mock
async def test_get_detail_degrades_to_empty_when_goodreads_returns_error():
    respx.get("https://www.goodreads.com/review/list_rss/12345").mock(return_value=httpx.Response(404))
    respx.get("https://www.goodreads.com/user/show/12345").mock(return_value=httpx.Response(404))
    plugin = make_plugin(user_id="12345", shelf="currently-reading")

    detail = await plugin.get_detail()

    assert detail["configured"] is True
    assert detail["books"] == []
    assert detail["error_code"] == "upstream_error"
    assert detail["user_id"] == "12345"


@respx.mock
async def test_get_summary_degrades_to_empty_when_goodreads_returns_error():
    respx.get("https://www.goodreads.com/review/list_rss/12345").mock(return_value=httpx.Response(404))
    respx.get("https://www.goodreads.com/user/show/12345").mock(return_value=httpx.Response(404))
    plugin = make_plugin(user_id="12345", shelf="currently-reading")

    summary = await plugin.get_summary()

    assert summary["configured"] is True
    assert summary["books"] == []
    assert summary["error_code"] == "upstream_error"
