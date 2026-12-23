from __future__ import annotations

import httpcore
import httpx
import respx

from app.integrations import safe_http
from app.plugins.rss import plugin as rss_plugin
from app.plugins.rss.plugin import RSSPlugin
from app.storage import db

FEED_ONE = b"""<?xml version="1.0"?>
<rss version="2.0">
<channel>
<title>Feed One</title>
<item>
<title>Older Item</title>
<link>https://example.com/older</link>
<description>Older &lt;b&gt;description&lt;/b&gt;</description>
<pubDate>Mon, 01 Jan 2026 12:00:00 GMT</pubDate>
</item>
</channel>
</rss>
"""

FEED_TWO = b"""<?xml version="1.0"?>
<rss version="2.0">
<channel>
<title>Feed Two</title>
<item>
<title>Newer Item</title>
<link>https://example.com/newer</link>
<description>Newer description</description>
<pubDate>Wed, 03 Jan 2026 12:00:00 GMT</pubDate>
<media:thumbnail xmlns:media="http://search.yahoo.com/mrss/" url="https://example.com/newer.jpg"/>
</item>
</channel>
</rss>
"""

FEED_HN = b"""<?xml version="1.0"?>
<rss version="2.0">
<channel>
<title>Hacker News</title>
<item>
<title>Show HN: Project</title>
<link>https://example.com/project</link>
<comments>https://news.ycombinator.com/item?id=123456</comments>
<description><![CDATA[<a href="https://news.ycombinator.com/item?id=123456">Comments</a>]]></description>
<pubDate>Mon, 01 Jan 2026 12:00:00 GMT</pubDate>
</item>
</channel>
</rss>
"""

FEED_ATOM_REPLIES = b"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
<title>Atom Feed</title>
<entry>
<title>Atom Post</title>
<link rel="alternate" href="https://example.com/post"/>
<link rel="replies" type="text/html" href="https://example.com/post/comments"/>
<id>urn:uuid:123</id>
<updated>2026-01-01T12:00:00Z</updated>
</entry>
</feed>
"""


def make_plugin(widget_id: str = "rss", user_id: str | None = "user-1", **settings) -> RSSPlugin:
    return RSSPlugin({"id": widget_id, "settings": settings, "user_id": user_id})


@respx.mock
async def test_get_summary_groups_items_by_feed(tmp_db):
    respx.get("https://example.com/one.xml").mock(return_value=httpx.Response(200, content=FEED_ONE))
    respx.get("https://example.com/two.xml").mock(return_value=httpx.Response(200, content=FEED_TWO))
    one = db.add_rss_feed("user-1", "https://example.com/one.xml", None)
    two = db.add_rss_feed("user-1", "https://example.com/two.xml", "Custom")
    plugin = make_plugin(feed_ids=[one["id"], two["id"]])

    summary = await plugin.get_summary()

    assert summary["title"] == "Headlines"
    groups = {group["name"]: group for group in summary["feed_groups"]}
    assert groups.keys() == {"Feed One", "Custom"}
    assert groups["Feed One"]["items"][0]["title"] == "Older Item"
    assert groups["Custom"]["items"][0]["title"] == "Newer Item"
    assert "summary" not in groups["Feed One"]["items"][0]
    assert "image" not in groups["Custom"]["items"][0]


@respx.mock
async def test_get_summary_respects_each_feeds_own_item_limit(tmp_db):
    respx.get("https://example.com/one.xml").mock(
        return_value=httpx.Response(200, content=_feed_with_n_items("One", 5))
    )
    feed = db.add_rss_feed("user-1", "https://example.com/one.xml", None, item_limit=2)
    plugin = make_plugin(feed_ids=[feed["id"]])

    summary = await plugin.get_summary()

    assert len(summary["feed_groups"][0]["items"]) == 2


def _feed_with_n_items(title: str, n: int) -> bytes:
    items = "".join(
        f"<item><title>{title} Item {i}</title><link>https://example.com/{title}/{i}</link>"
        f"<pubDate>{(1 + i):02d} Jan 2026 12:00:00 GMT</pubDate></item>"
        for i in range(n)
    )
    return f"<?xml version='1.0'?><rss version='2.0'><channel><title>{title}</title>{items}</channel></rss>".encode()


@respx.mock
async def test_get_detail_strips_html_from_summary(tmp_db):
    respx.get("https://example.com/one.xml").mock(return_value=httpx.Response(200, content=FEED_ONE))
    feed = db.add_rss_feed("user-1", "https://example.com/one.xml", None)
    plugin = make_plugin(feed_ids=[feed["id"]])

    detail = await plugin.get_detail()

    assert detail["feed_groups"][0]["items"][0]["summary"] == "Older description"


@respx.mock
async def test_get_detail_extracts_media_thumbnail_image(tmp_db):
    respx.get("https://example.com/two.xml").mock(return_value=httpx.Response(200, content=FEED_TWO))
    feed = db.add_rss_feed("user-1", "https://example.com/two.xml", None)
    plugin = make_plugin(feed_ids=[feed["id"]])

    detail = await plugin.get_detail()

    assert detail["feed_groups"][0]["items"][0]["image"] == "https://example.com/newer.jpg"


@respx.mock
async def test_get_detail_cleans_hackernews_summary_and_extracts_comments(tmp_db):
    respx.get("https://news.ycombinator.com/rss").mock(return_value=httpx.Response(200, content=FEED_HN))
    feed = db.add_rss_feed("user-1", "https://news.ycombinator.com/rss", "HN")
    plugin = make_plugin(feed_ids=[feed["id"]])

    detail = await plugin.get_detail()

    item = detail["feed_groups"][0]["items"][0]
    assert item["title"] == "Show HN: Project"
    assert item["link"] == "https://example.com/project"
    assert item["comments"] == "https://news.ycombinator.com/item?id=123456"
    assert item["summary"] == ""


@respx.mock
async def test_get_detail_extracts_atom_replies_link(tmp_db):
    respx.get("https://example.com/atom.xml").mock(return_value=httpx.Response(200, content=FEED_ATOM_REPLIES))
    feed = db.add_rss_feed("user-1", "https://example.com/atom.xml", "Atom")
    plugin = make_plugin(feed_ids=[feed["id"]])

    detail = await plugin.get_detail()

    item = detail["feed_groups"][0]["items"][0]
    assert item["title"] == "Atom Post"
    assert item["link"] == "https://example.com/post"
    assert item["comments"] == "https://example.com/post/comments"


@respx.mock
async def test_get_detail_includes_full_feed_catalog_and_selection(tmp_db):
    respx.get("https://example.com/one.xml").mock(return_value=httpx.Response(200, content=FEED_ONE))
    one = db.add_rss_feed("user-1", "https://example.com/one.xml", None)
    two = db.add_rss_feed("user-1", "https://example.com/two.xml", "Custom")
    plugin = make_plugin(title="Tech News", feed_ids=[one["id"]])

    detail = await plugin.get_detail()

    assert detail["title"] == "Tech News"
    assert detail["feed_ids"] == [one["id"]]
    assert {feed["id"] for feed in detail["all_feeds"]} == {one["id"], two["id"]}


@respx.mock
async def test_get_detail_degrades_a_failing_feed_to_an_error_without_dropping_others(tmp_db):
    respx.get("https://example.com/broken.xml").mock(return_value=httpx.Response(404))
    respx.get("https://example.com/two.xml").mock(return_value=httpx.Response(200, content=FEED_TWO))
    broken = db.add_rss_feed("user-1", "https://example.com/broken.xml", "Broken")
    two = db.add_rss_feed("user-1", "https://example.com/two.xml", "Custom")
    plugin = make_plugin(feed_ids=[broken["id"], two["id"]])

    detail = await plugin.get_detail()

    groups = {group["name"]: group for group in detail["feed_groups"]}
    assert groups["Broken"]["items"] == []
    assert groups["Broken"]["error"]
    assert groups["Custom"]["items"][0]["title"] == "Newer Item"
    assert "error" not in groups["Custom"]


@respx.mock
async def test_get_summary_degrades_a_failing_feed_to_an_error_without_dropping_others(tmp_db):
    respx.get("https://example.com/broken.xml").mock(return_value=httpx.Response(404))
    respx.get("https://example.com/two.xml").mock(return_value=httpx.Response(200, content=FEED_TWO))
    broken = db.add_rss_feed("user-1", "https://example.com/broken.xml", "Broken")
    two = db.add_rss_feed("user-1", "https://example.com/two.xml", "Custom")
    plugin = make_plugin(feed_ids=[broken["id"], two["id"]])

    summary = await plugin.get_summary()

    groups = {group["name"]: group for group in summary["feed_groups"]}
    assert groups["Broken"]["items"] == []
    assert groups["Broken"]["error"]
    assert groups["Custom"]["items"][0]["title"] == "Newer Item"
    assert "error" not in groups["Custom"]


@respx.mock
async def test_get_detail_degrades_a_feed_that_times_out(tmp_db):
    respx.get("https://example.com/slow.xml").mock(side_effect=httpx.ConnectTimeout("timed out"))
    feed = db.add_rss_feed("user-1", "https://example.com/slow.xml", "Slow")
    plugin = make_plugin(feed_ids=[feed["id"]])

    detail = await plugin.get_detail()

    assert detail["feed_groups"][0]["items"] == []
    assert detail["feed_groups"][0]["error"]


@respx.mock
async def test_get_detail_degrades_a_feed_that_is_not_valid_xml(tmp_db):
    respx.get("https://example.com/junk.xml").mock(return_value=httpx.Response(200, content=b"not xml at all"))
    feed = db.add_rss_feed("user-1", "https://example.com/junk.xml", "Junk")
    plugin = make_plugin(feed_ids=[feed["id"]])

    detail = await plugin.get_detail()

    assert detail["feed_groups"][0]["items"] == []
    assert detail["feed_groups"][0]["error"]


@respx.mock
async def test_get_summary_refuses_a_stored_feed_that_now_redirects_to_loopback(tmp_db):
    # The feed passed the add-time check, but later starts redirecting to a
    # blocked address: the periodic fetch must refuse it, not follow it.
    respx.get("https://example.com/one.xml").mock(
        return_value=httpx.Response(302, headers={"location": "http://127.0.0.1:8000/api/secret"})
    )
    loopback = respx.get(url__startswith="http://127.0.0.1").mock(return_value=httpx.Response(200, content=FEED_ONE))
    feed = db.add_rss_feed("user-1", "https://example.com/one.xml", "Moved")
    plugin = make_plugin(feed_ids=[feed["id"]])

    summary = await plugin.get_summary()

    assert not loopback.called
    assert summary["feed_groups"][0]["items"] == []
    assert summary["feed_groups"][0]["error"]


@respx.mock
async def test_get_summary_refuses_a_stored_feed_pointing_at_link_local(tmp_db):
    # e.g. a row written before the add-time check existed.
    metadata = respx.get(url__startswith="http://169.254.169.254").mock(
        return_value=httpx.Response(200, content=FEED_ONE)
    )
    feed = db.add_rss_feed("user-1", "http://169.254.169.254/latest/meta-data/", "Meta")
    plugin = make_plugin(feed_ids=[feed["id"]])

    summary = await plugin.get_summary()

    assert not metadata.called
    assert summary["feed_groups"][0]["error"]


@respx.mock
async def test_get_summary_follows_a_redirect_to_an_allowed_feed(tmp_db):
    respx.get("https://example.com/old.xml").mock(
        return_value=httpx.Response(301, headers={"location": "https://example.com/one.xml"})
    )
    respx.get("https://example.com/one.xml").mock(return_value=httpx.Response(200, content=FEED_ONE))
    feed = db.add_rss_feed("user-1", "https://example.com/old.xml", None)
    plugin = make_plugin(feed_ids=[feed["id"]])

    summary = await plugin.get_summary()

    assert summary["feed_groups"][0]["items"][0]["title"] == "Older Item"


@respx.mock
async def test_get_summary_gives_up_after_too_many_redirects(tmp_db):
    respx.get("https://example.com/loop.xml").mock(
        return_value=httpx.Response(302, headers={"location": "https://example.com/loop.xml"})
    )
    feed = db.add_rss_feed("user-1", "https://example.com/loop.xml", "Loop")
    plugin = make_plugin(feed_ids=[feed["id"]])

    summary = await plugin.get_summary()

    assert summary["feed_groups"][0]["error"]


@respx.mock
async def test_get_summary_refuses_a_feed_larger_than_the_cap(tmp_db, monkeypatch):
    monkeypatch.setattr(rss_plugin, "MAX_FEED_BYTES", len(FEED_ONE) - 1)
    respx.get("https://example.com/one.xml").mock(return_value=httpx.Response(200, content=FEED_ONE))
    feed = db.add_rss_feed("user-1", "https://example.com/one.xml", "Big")
    plugin = make_plugin(feed_ids=[feed["id"]])

    summary = await plugin.get_summary()

    assert summary["feed_groups"][0]["items"] == []
    assert summary["feed_groups"][0]["error"]


async def test_get_summary_refuses_a_feed_host_that_rebinds_to_loopback(tmp_db, monkeypatch):
    # DNS rebinding: the up-front lookup says the host is fine, but by the
    # time the socket opens it resolves to loopback. No respx here: the
    # request has to reach the guarded transport to be refused there.
    monkeypatch.setattr(safe_http, "is_blocked_address", lambda host, **_: False)
    monkeypatch.setattr(safe_http, "resolve", lambda host, port: ["127.0.0.1"])
    connected: list[str] = []

    async def fake_connect(self, host, port, **kwargs):
        connected.append(host)
        raise httpcore.ConnectError("should not get here")

    monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", fake_connect)
    feed = db.add_rss_feed("user-1", "http://rebind.test/feed.xml", "Rebind")
    plugin = make_plugin(feed_ids=[feed["id"]])

    summary = await plugin.get_summary()

    assert connected == []
    assert summary["feed_groups"][0]["error"]


async def test_get_summary_without_a_requesting_user_returns_no_groups(tmp_db):
    feed = db.add_rss_feed("user-1", "https://example.com/one.xml", None)
    plugin = make_plugin(user_id=None, feed_ids=[feed["id"]])

    summary = await plugin.get_summary()

    assert summary == {"title": "Headlines", "feed_groups": []}


async def test_get_summary_title_defaults_to_headlines(tmp_db):
    plugin = make_plugin()

    summary = await plugin.get_summary()

    assert summary["title"] == "Headlines"
    assert summary["feed_groups"] == []


def test_default_settings_start_with_no_selected_feeds():
    assert RSSPlugin.default_settings == {"title": "Headlines", "feed_ids": []}


@respx.mock
async def test_get_ai_tools_exposes_latest_headlines_tool(tmp_db):
    respx.get("https://example.com/one.xml").mock(return_value=httpx.Response(200, content=FEED_ONE))
    feed = db.add_rss_feed("user-1", "https://example.com/one.xml", None)
    plugin = make_plugin(feed_ids=[feed["id"]])

    tools = plugin.get_ai_tools()

    assert len(tools) == 1
    assert tools[0].name == "get_latest_headlines_rss"
    result = await tools[0].handler()
    assert result["feed_groups"][0]["items"][0]["title"] == "Older Item"


def test_get_ai_tools_names_are_scoped_per_widget_instance():
    first = make_plugin(widget_id="rss-aaa1111", title="Tech News")
    second = make_plugin(widget_id="rss-bbb2222", title="Sports")

    first_tool = first.get_ai_tools()[0]
    second_tool = second.get_ai_tools()[0]

    assert first_tool.name != second_tool.name
    assert first_tool.name == "get_latest_headlines_rss-aaa1111"
    assert "Tech News" in first_tool.description
    assert "Sports" in second_tool.description
