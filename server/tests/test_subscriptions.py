"""Subscriptions API + feed refresh, against a fake web server behind the real SSRF guard."""

from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from podpod.feeds.refresh import FeedError, normalize_feed_url
from podpod.jobs import refresh_due_feeds
from podpod.net.guard import make_client

from .conftest import days
from .fakeweb import FakeWeb
from .feeds import day, item, rss

pytestmark = pytest.mark.anyio

FEED = "http://show.test/feed.xml"


@pytest.fixture
async def web(app: FastAPI) -> AsyncIterator[FakeWeb]:
    async with FakeWeb() as fake:
        await app.state.http.aclose()
        app.state.http = make_client(fake.backend())
        yield fake


@pytest.mark.parametrize(
    ("raw", "url"),
    [
        ("show.example/feed.xml", "https://show.example/feed.xml"),
        ("  https://show.example/feed  ", "https://show.example/feed"),
        ("feed://show.example/rss", "https://show.example/rss"),
        ("http://show.example/rss", "http://show.example/rss"),
    ],
)
def test_normalize_feed_url(raw: str, url: str) -> None:
    assert normalize_feed_url(raw) == url


@pytest.mark.parametrize("raw", ["javascript:alert(1)", "ftp://x.example/feed", "https://"])
def test_normalize_feed_url_refuses(raw: str) -> None:
    with pytest.raises(FeedError):
        normalize_feed_url(raw)


def three_episodes() -> str:
    return rss(
        item("Ep 3", guid="g3", date=day(3), url="http://cdn.test/3.mp3"),
        item("Ep 2", guid="g2", date=day(2), url="http://cdn.test/2.mp3"),
        item("Ep 1", guid="g1", date=day(1), url="http://cdn.test/1.mp3"),
    )


async def test_subscribe_and_list_episodes(make_account, web: FakeWeb) -> None:
    web.add(FEED, three_episodes(), etag='"v1"')
    me = await make_account()
    created = await me.client.post("/api/subscriptions", json={"url": FEED, "start": "all"})
    assert created.status_code == 201, created.text
    sub = created.json()
    assert sub["feed"]["title"] == "Test Show" and sub["episode_count"] == 3 and sub["mode"] == "follow"
    assert sub["listen_from"] is None

    episodes = (await me.client.get(f"/api/subscriptions/{sub['id']}/episodes")).json()
    assert [e["title"] for e in episodes] == ["Ep 1", "Ep 2", "Ep 3"]  # follow: oldest first
    newest = (
        await me.client.get(f"/api/subscriptions/{sub['id']}/episodes", params={"order": "newest_first"})
    ).json()
    assert [e["title"] for e in newest] == ["Ep 3", "Ep 2", "Ep 1"]

    again = await me.client.post("/api/subscriptions", json={"url": FEED})
    assert again.status_code == 409


async def test_start_now_marks_back_catalog(make_account, web: FakeWeb) -> None:
    web.add(FEED, three_episodes())
    me = await make_account()
    sub = (await me.client.post("/api/subscriptions", json={"url": FEED})).json()
    assert sub["listen_from"] is not None
    episodes = (await me.client.get(f"/api/subscriptions/{sub['id']}/episodes")).json()
    assert all(e["before_listen_from"] for e in episodes)


async def test_feed_is_shared_between_users(make_account, web: FakeWeb) -> None:
    web.add(FEED, three_episodes())
    alice, bob = await make_account(), await make_account()
    a = (await alice.client.post("/api/subscriptions", json={"url": FEED})).json()
    b = (await bob.client.post("/api/subscriptions", json={"url": FEED})).json()
    assert a["feed"]["id"] == b["feed"]["id"]
    assert len([r for r in web.requests if r[1] == "/feed.xml"]) == 1  # fetched once
    # Bob can't see or touch Alice's subscription.
    assert (await bob.client.get(f"/api/subscriptions/{a['id']}/episodes")).status_code == 404
    assert (await bob.client.delete(f"/api/subscriptions/{a['id']}")).status_code == 404
    assert [s["id"] for s in (await bob.client.get("/api/subscriptions")).json()] == [b["id"]]


@pytest.mark.parametrize(
    ("url", "message"),
    [
        ("http://127.0.0.1:9000/", "non-public address"),
        ("http://localhost/", "non-public address"),
        ("http://show.test/missing.xml", "HTTP 404"),
        ("http://show.test/page.html", "isn't a podcast feed"),
        ("javascript:alert(1)", "doesn't look like a feed URL"),
    ],
)
async def test_bad_urls_are_refused(make_account, web: FakeWeb, url: str, message: str) -> None:
    web.add("http://show.test/page.html", "<html><body>hi</body></html>")
    me = await make_account()
    response = await me.client.post("/api/subscriptions", json={"url": url})
    assert response.status_code == 422 and message in response.json()["detail"], response.text
    assert (await me.client.get("/api/subscriptions")).json() == []


async def test_refresh_adds_updates_and_marks_gone(app: FastAPI, make_account, web: FakeWeb) -> None:
    web.add(FEED, three_episodes(), etag='"v1"')
    me = await make_account()
    sub = (await me.client.post("/api/subscriptions", json={"url": FEED, "start": "all"})).json()

    # Nothing changed: the server answers 304 to our If-None-Match, and nothing is rewritten.
    await refresh_due_feeds(app.state.sessionmaker, app.state.http, days(-1))
    assert web.requests[-1][2].get("if-none-match") == '"v1"'

    web.add(
        FEED,
        rss(
            item("Ep 4", guid="g4", date=day(4), url="http://cdn.test/4.mp3"),
            item("Ep 3 (fixed title)", guid="g3", date=day(3), url="http://cdn.test/3.mp3?ad=xyz"),
            item("Ep 2", guid="g2", date=day(2), url="http://cdn.test/2.mp3"),
        ),
        etag='"v2"',
    )
    await refresh_due_feeds(app.state.sessionmaker, app.state.http, days(-1))
    episodes = (await me.client.get(f"/api/subscriptions/{sub['id']}/episodes")).json()
    assert [(e["title"], e["gone_from_feed"]) for e in episodes] == [
        ("Ep 1", True),  # pruned from the feed, kept by us
        ("Ep 2", False),
        ("Ep 3 (fixed title)", False),
        ("Ep 4", False),
    ]


async def test_refresh_follows_permanent_moves_and_records_errors(
    app: FastAPI, make_account, web: FakeWeb
) -> None:
    web.add(FEED, three_episodes())
    me = await make_account()
    sub = (await me.client.post("/api/subscriptions", json={"url": FEED})).json()

    web.add(FEED, status=301, location="http://new-host.test/feed.xml")
    web.add("http://new-host.test/feed.xml", three_episodes())
    refreshed = (await me.client.post(f"/api/subscriptions/{sub['id']}/refresh")).json()
    assert refreshed["feed"]["url"] == "http://new-host.test/feed.xml"
    assert refreshed["episode_count"] == 3  # same episodes, not duplicates

    web.add("http://new-host.test/feed.xml", status=500)
    failed = (await me.client.post(f"/api/subscriptions/{sub['id']}/refresh")).json()
    assert failed["feed"]["last_error"] == "Couldn't fetch the feed: HTTP 500"


async def test_temporary_redirect_keeps_the_url(make_account, web: FakeWeb) -> None:
    web.add(FEED, status=302, location="http://cdn-feeds.test/x.xml")
    web.add("http://cdn-feeds.test/x.xml", three_episodes())
    me = await make_account()
    sub = (await me.client.post("/api/subscriptions", json={"url": FEED})).json()
    assert sub["feed"]["url"] == FEED


async def test_order_mode_and_move(make_account, web: FakeWeb) -> None:
    me = await make_account()
    ids = []
    for name in "abc":
        web.add(f"http://{name}.test/feed.xml", rss(title=f"Show {name}"))
        ids.append(
            (await me.client.post("/api/subscriptions", json={"url": f"http://{name}.test/feed.xml"})).json()[
                "id"
            ]
        )

    def titles(subs: list[dict]) -> list[str]:
        return [s["feed"]["title"][-1] for s in subs]

    assert titles((await me.client.get("/api/subscriptions")).json()) == ["a", "b", "c"]
    await me.client.post(f"/api/subscriptions/{ids[2]}/move", json={"after_id": None})
    assert titles((await me.client.get("/api/subscriptions")).json()) == ["c", "a", "b"]
    await me.client.post(f"/api/subscriptions/{ids[2]}/move", json={"after_id": ids[0]})
    assert titles((await me.client.get("/api/subscriptions")).json()) == ["a", "c", "b"]

    # Browse subscriptions come after every follow one, whatever their rank.
    patched = (await me.client.patch(f"/api/subscriptions/{ids[0]}", json={"mode": "browse"})).json()
    assert patched["mode"] == "browse"
    assert titles((await me.client.get("/api/subscriptions")).json()) == ["c", "b", "a"]

    assert (await me.client.delete(f"/api/subscriptions/{ids[1]}")).status_code == 204
    assert titles((await me.client.get("/api/subscriptions")).json()) == ["c", "a"]
