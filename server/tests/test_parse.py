import pytest
from podpod.feeds import parse

from . import feeds


@pytest.mark.parametrize(
    ("raw", "seconds"),
    [
        ("1:02:03", 3723),
        ("62:03", 3723),
        ("3723", 3723),
        ("3723.4", 3723),
        ("", None),
        ("abc", None),
        ("-5", None),
        ("NaN", None),
        ("inf", None),
        ("1e300", None),
        (None, None),
    ],
)
def test_parse_duration(raw: str | None, seconds: int | None) -> None:
    assert parse.parse_duration(raw) == seconds


def test_absurd_numbers_do_not_break_the_feed() -> None:
    huge = f"<itunes:episode>{10**30}</itunes:episode>"
    item = feeds.item("a", url="https://cdn.test/a.mp3", duration="NaN", extra=huge)
    (episode,) = parse.parse_feed(feeds.rss(item).encode()).episodes
    assert (episode.duration_s, episode.itunes_episode) == (None, None)


def test_identity_prefers_guid_then_url_without_query() -> None:
    assert parse.episode_identity(" abc ", "https://a/x.mp3", "T", None) == parse.episode_identity(
        "abc", None, "Other", None
    )
    # Tracking parameters change between fetches; the episode doesn't.
    assert parse.episode_identity(
        None, "https://CDN.test/ep.mp3?token=1", "T", None
    ) == parse.episode_identity(None, "https://cdn.test/ep.mp3?token=2#t", "T", None)
    assert parse.episode_identity(None, None, "  Hello   World ", "x") == parse.episode_identity(
        None, None, "hello world", "x"
    )


def test_parse_basic_feed() -> None:
    feed = parse.parse_feed(
        feeds.rss(
            feeds.item(
                "Ep 2",
                guid="g2",
                date=feeds.day(2),
                url="https://cdn.test/2.mp3",
                duration="1:00:00",
                extra="<itunes:episode>2</itunes:episode><itunes:episodeType>full</itunes:episodeType>",
            ),
            feeds.item("Ep 1", guid="g1", date=feeds.day(1), url="https://cdn.test/1.mp3"),
            feeds.item("Blog post without audio", guid="g0", date=feeds.day(0)),
            feeds.item(
                "Trailer video", guid="v", date=feeds.day(0), url="https://cdn.test/t.mp4", mime="video/mp4"
            ),
        ).encode()
    )
    assert (
        feed.title == "Test Show"
        and feed.author == "Someone"
        and feed.artwork_url == "https://show.test/art.jpg"
    )
    assert [e.title for e in feed.episodes] == ["Ep 2", "Ep 1", "Trailer video"]
    ep2 = feed.episodes[0]
    assert ep2.duration_s == 3600 and ep2.itunes_episode == 2 and ep2.episode_type == "full"
    assert ep2.pub_date == feeds.day(2) and ep2.enclosure_length == 1234 and ep2.feed_index == 0
    assert feed.episodes[2].is_video


def test_titles_escaped_twice() -> None:
    feed = parse.parse_feed(
        feeds.rss(
            feeds.item("Raphaël d&amp;#x27;Hervez", url="http://cdn.test/1.mp3"),
            title="Q&amp;amp;A",
        ).encode()
    )
    assert feed.title == "Q&A"
    assert feed.episodes[0].title == "Raphaël d'Hervez"


def test_duplicate_items_keep_the_first() -> None:
    feed = parse.parse_feed(
        feeds.rss(
            feeds.item("New", guid="g", url="https://cdn.test/a.mp3"),
            feeds.item("Old", guid="g", url="https://cdn.test/b.mp3"),
        ).encode()
    )
    assert [e.title for e in feed.episodes] == ["New"]


def test_not_a_feed() -> None:
    with pytest.raises(parse.FeedParseError):
        parse.parse_feed(b"<html><body>hello</body></html>")


def test_external_entities_are_not_resolved(tmp_path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("TOPSECRET")
    prolog = f'<!DOCTYPE rss [<!ENTITY xxe SYSTEM "file://{secret}">]>'
    feed = parse.parse_feed(
        feeds.rss(feeds.item("&xxe;", guid="g", url="https://cdn.test/a.mp3"), prolog=prolog).encode()
    )
    assert all("TOPSECRET" not in e.title for e in feed.episodes)


def test_billion_laughs_does_not_blow_up() -> None:
    lol = "".join(
        f'<!ENTITY l{i} "{"&l" + str(i - 1) + ";" * 1}{("&l" + str(i - 1) + ";") * 9}">' for i in range(1, 10)
    )
    prolog = f'<!DOCTYPE rss [<!ENTITY l0 "lol">{lol}]>'
    feed = parse.parse_feed(
        feeds.rss(feeds.item("&l9;", guid="g", url="https://cdn.test/a.mp3"), prolog=prolog).encode()
    )
    assert all(len(e.title) < 10_000 for e in feed.episodes)


def test_episode_image_and_longest_description() -> None:
    extra = (
        '<itunes:image href="http://cdn.test/1.jpg"/><description>Short</description>'
        "<content:encoded><![CDATA[<p>Much longer</p>]]></content:encoded>"
    )
    items = [
        feeds.item("a", url="http://cdn.test/a.mp3", extra=extra),
        feeds.item("b", url="http://cdn.test/b.mp3"),
    ]
    a, b = parse.parse_feed(feeds.rss(*items).encode()).episodes
    assert (a.image_url, a.description) == ("http://cdn.test/1.jpg", "<p>Much longer</p>")
    assert (b.image_url, b.description) == (None, None)


@pytest.mark.parametrize(
    ("tags", "author"),
    [
        ("<itunes:author>France Inter</itunes:author>", "France Inter"),
        ("<itunes:author>Someone (BBC)</itunes:author>", "Someone (BBC)"),
        ("<managingEditor>ann@show.test (Ann)</managingEditor>", "Ann"),
        ("<itunes:author>Ann</itunes:author><managingEditor>ann@show.test</managingEditor>", "Ann"),
    ],
)
@pytest.mark.parametrize(
    "owner",
    [
        "",
        "<itunes:owner><itunes:email>bob@host.test</itunes:email></itunes:owner>",
        "<itunes:owner>\n<itunes:name>Bob</itunes:name><itunes:email>bob@host.test</itunes:email></itunes:owner>",
    ],
)
def test_author_is_not_the_owner(tags: str, author: str, owner: str) -> None:
    feed = feeds.rss(tags, owner).replace("<itunes:author>Someone</itunes:author>", "")
    assert parse.parse_feed(feed.encode()).author == author


@pytest.mark.parametrize(
    ("tags", "categories"),
    [
        ("", []),
        ("<itunes:keywords>jazz,rock</itunes:keywords><category>Songs</category>", []),
        ("<itunes:category text='Society &amp; Culture' />", ["Society & Culture"]),
        ('<itunes:category text="Arts"></itunes:category><itunes:category text="News"/>', ["Arts", "News"]),
        (
            """<itunes:category text="Music">
            <itunes:category text="Music History"/>
            </itunes:category>
            <itunes:category text="Music"><itunes:category text="Music Interviews"/></itunes:category>
            <itunes:category text="Music"/>""",
            ["Music History", "Music Interviews"],
        ),
        (
            feeds.item("Ep", extra='<itunes:category text="Ignored"/>') + '<itunes:category text="News"/>',
            ["News"],
        ),
    ],
)
def test_categories(tags: str, categories: list[str]) -> None:
    assert parse.parse_feed(feeds.rss(tags).encode()).categories == categories
