import pytest
from podpod.feeds.parse import FeedParseError, episode_identity, parse_duration, parse_feed

from .feeds import day, item, rss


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
        (None, None),
    ],
)
def test_parse_duration(raw: str | None, seconds: int | None) -> None:
    assert parse_duration(raw) == seconds


def test_identity_prefers_guid_then_url_without_query() -> None:
    assert episode_identity(" abc ", "https://a/x.mp3", "T", None) == episode_identity(
        "abc", None, "Other", None
    )
    # Tracking parameters change between fetches; the episode doesn't.
    assert episode_identity(None, "https://CDN.test/ep.mp3?token=1", "T", None) == episode_identity(
        None, "https://cdn.test/ep.mp3?token=2#t", "T", None
    )
    assert episode_identity(None, None, "  Hello   World ", "x") == episode_identity(
        None, None, "hello world", "x"
    )


def test_parse_basic_feed() -> None:
    feed = parse_feed(
        rss(
            item(
                "Ep 2",
                guid="g2",
                date=day(2),
                url="https://cdn.test/2.mp3",
                duration="1:00:00",
                extra="<itunes:episode>2</itunes:episode><itunes:episodeType>full</itunes:episodeType>",
            ),
            item("Ep 1", guid="g1", date=day(1), url="https://cdn.test/1.mp3"),
            item("Blog post without audio", guid="g0", date=day(0)),
            item("Trailer video", guid="v", date=day(0), url="https://cdn.test/t.mp4", mime="video/mp4"),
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
    assert ep2.pub_date == day(2) and ep2.enclosure_length == 1234 and ep2.feed_index == 0
    assert feed.episodes[2].is_video


def test_duplicate_items_keep_the_first() -> None:
    feed = parse_feed(
        rss(
            item("New", guid="g", url="https://cdn.test/a.mp3"),
            item("Old", guid="g", url="https://cdn.test/b.mp3"),
        ).encode()
    )
    assert [e.title for e in feed.episodes] == ["New"]


def test_not_a_feed() -> None:
    with pytest.raises(FeedParseError):
        parse_feed(b"<html><body>hello</body></html>")


def test_external_entities_are_not_resolved(tmp_path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("TOPSECRET")
    prolog = f'<!DOCTYPE rss [<!ENTITY xxe SYSTEM "file://{secret}">]>'
    feed = parse_feed(rss(item("&xxe;", guid="g", url="https://cdn.test/a.mp3"), prolog=prolog).encode())
    assert all("TOPSECRET" not in e.title for e in feed.episodes)


def test_billion_laughs_does_not_blow_up() -> None:
    lol = "".join(
        f'<!ENTITY l{i} "{"&l" + str(i - 1) + ";" * 1}{("&l" + str(i - 1) + ";") * 9}">' for i in range(1, 10)
    )
    prolog = f'<!DOCTYPE rss [<!ENTITY l0 "lol">{lol}]>'
    feed = parse_feed(rss(item("&l9;", guid="g", url="https://cdn.test/a.mp3"), prolog=prolog).encode())
    assert all(len(e.title) < 10_000 for e in feed.episodes)
