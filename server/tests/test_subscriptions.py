"""Subscriptions API + feed refresh, against a fake web server behind the real SSRF guard."""

import fastapi
import pytest
from podpod import db, jobs
from podpod.feeds import refresh

from . import conftest, fakeweb, feeds

pytestmark = pytest.mark.anyio

FEED = "http://show.test/feed.xml"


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
    assert refresh.normalize_feed_url(raw) == url


@pytest.mark.parametrize("raw", ["javascript:alert(1)", "ftp://x.example/feed", "https://"])
def test_normalize_feed_url_refuses(raw: str) -> None:
    with pytest.raises(refresh.FeedError):
        refresh.normalize_feed_url(raw)


def three_episodes() -> str:
    return feeds.rss(
        feeds.item("Ep 3", guid="g3", date=feeds.day(3), url="http://cdn.test/3.mp3"),
        feeds.item("Ep 2", guid="g2", date=feeds.day(2), url="http://cdn.test/2.mp3"),
        feeds.item("Ep 1", guid="g1", date=feeds.day(1), url="http://cdn.test/1.mp3"),
    )


async def test_subscribe_and_list_episodes(make_account, web: fakeweb.FakeWeb) -> None:
    web.add(FEED, three_episodes(), etag='"v1"')
    me = await make_account()
    created = await me.client.post("/api/subscriptions", json={"url": FEED, "start": "beginning"})
    assert created.status_code == 201, created.text
    sub = created.json()
    assert sub["feed"]["title"] == "Test Show" and sub["episode_count"] == 3
    assert sub["pivot_at"] is None

    episodes = (await me.client.get(f"/api/subscriptions/{sub['id']}/episodes")).json()
    assert [e["title"] for e in episodes] == ["Ep 1", "Ep 2", "Ep 3"]

    again = await me.client.post("/api/subscriptions", json={"url": FEED})
    assert again.status_code == 409


async def test_pivot(make_account, web: fakeweb.FakeWeb) -> None:
    web.add(
        FEED,
        feeds.rss(
            *(
                feeds.item(f"Ep {n}", guid=f"g{n}", date=feeds.day(n), url=f"http://cdn.test/{n}.mp3")
                for n in (5, 4, 3, 2, 1)
            )
        ),
    )
    me = await make_account()
    sub = (await me.client.post("/api/subscriptions", json={"url": FEED, "start": "beginning"})).json()
    path = f"/api/subscriptions/{sub['id']}"
    dates = {e["title"]: e["pub_date"] for e in (await me.client.get(f"{path}/episodes")).json()}

    async def listing() -> list[tuple[str, str]]:
        return [(e["title"], e["side"]) for e in (await me.client.get(f"{path}/episodes")).json()]

    patched = await me.client.patch(path, json={"pivot_at": dates["Ep 4"]})
    assert patched.status_code == 200, patched.text
    assert await listing() == [
        ("Ep 4", "new"),
        ("Ep 5", "new"),
        ("Ep 3", "old"),
        ("Ep 2", "old"),
        ("Ep 1", "old"),
    ]

    # A field that isn't sent stays; null clears it.
    await me.client.patch(path, json={"paused": True})
    assert (await listing())[0] == ("Ep 4", "new")
    await me.client.patch(path, json={"pivot_at": None})
    assert await listing() == [(f"Ep {n}", "new") for n in range(1, 6)]

    naive = await me.client.patch(path, json={"pivot_at": "2026-01-01T00:00:00"})
    assert naive.status_code == 422


async def test_new_episodes_are_counted(make_account, web: fakeweb.FakeWeb) -> None:
    web.add(FEED, three_episodes())
    me, other = await make_account(), await make_account()
    sub = (await me.client.post("/api/subscriptions", json={"url": FEED, "start": "beginning"})).json()
    theirs = await other.client.post("/api/subscriptions", json={"url": FEED, "start": "now"})
    assert sub["following_count"] == 3 and theirs.json()["following_count"] == 0

    path = f"/api/subscriptions/{sub['id']}"
    episodes = {e["title"]: e for e in (await me.client.get(f"{path}/episodes")).json()}
    at = db.utcnow().isoformat()
    await me.client.patch(
        f"/api/episodes/{episodes['Ep 3']['id']}/state", json={"at": at, "status": "played"}
    )
    patched = await me.client.patch(path, json={"pivot_at": episodes["Ep 2"]["pub_date"]})
    out = patched.json()
    assert (out["following_count"], out["backlog_count"]) == (1, 1)


async def test_a_series_across_the_pivot_counts_as_followed(make_account, web: fakeweb.FakeWeb) -> None:
    parts = [
        feeds.item(f"Rome {n}/2", guid=f"r{n}", date=feeds.day(n), url=f"http://cdn.test/r{n}.mp3")
        for n in (2, 1)
    ]
    web.add(FEED, feeds.rss(*parts))
    me = await make_account()
    sub = (await me.client.post("/api/subscriptions", json={"url": FEED})).json()
    assert sub["following_count"] == 0
    pivot = {"pivot_at": feeds.day(2).isoformat()}
    patched = await me.client.patch(f"/api/subscriptions/{sub['id']}", json=pivot)
    assert patched.json()["following_count"] == 2


async def test_filters(make_account, web: fakeweb.FakeWeb) -> None:
    web.add(FEED, three_episodes())
    me = await make_account()
    sub = (await me.client.post("/api/subscriptions", json={"url": FEED, "start": "beginning"})).json()
    path = f"/api/subscriptions/{sub['id']}"

    async def waiting() -> list[str]:
        return [i["title"] for i in (await me.client.get("/api/stack")).json()["items"]]

    patched = await me.client.patch(path, json={"filters": {"only": ["ep"], "skip": ["2"]}})
    assert patched.json()["filters"]["skip"] == ["2"]
    assert patched.json()["following_count"] == 2
    assert await waiting() == ["Ep 1", "Ep 3"]
    episodes = (await me.client.get(f"{path}/episodes")).json()
    assert [e["left_out"] for e in episodes] == [False, True, False]

    await me.client.patch(path, json={"filters": {}})
    assert await waiting() == ["Ep 1", "Ep 2", "Ep 3"]


async def test_same_date_uses_episode_number(make_account, web: fakeweb.FakeWeb) -> None:
    def part(n: int) -> str:
        return feeds.item(
            f"Part {n}",
            guid=f"p{n}",
            date=feeds.day(1),
            url=f"http://cdn.test/p{n}.mp3",
            extra=f"<itunes:episode>{n}</itunes:episode>",
        )

    web.add(FEED, feeds.rss(part(2), part(3), part(1)))
    me = await make_account()
    sub = (await me.client.post("/api/subscriptions", json={"url": FEED, "start": "beginning"})).json()
    episodes = (await me.client.get(f"/api/subscriptions/{sub['id']}/episodes")).json()
    assert [e["title"] for e in episodes] == ["Part 1", "Part 2", "Part 3"]


async def test_start_now_puts_the_back_catalog_on_the_old_side(make_account, web: fakeweb.FakeWeb) -> None:
    web.add(FEED, three_episodes())
    me = await make_account()
    sub = (await me.client.post("/api/subscriptions", json={"url": FEED})).json()
    assert sub["pivot_at"] is not None
    episodes = (await me.client.get(f"/api/subscriptions/{sub['id']}/episodes")).json()
    assert [(e["title"], e["side"]) for e in episodes] == [
        ("Ep 3", "old"),
        ("Ep 2", "old"),
        ("Ep 1", "old"),
    ]


async def test_feed_is_shared_between_users(make_account, web: fakeweb.FakeWeb) -> None:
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
async def test_bad_urls_are_refused(make_account, web: fakeweb.FakeWeb, url: str, message: str) -> None:
    web.add("http://show.test/page.html", "<html><body>hi</body></html>")
    me = await make_account()
    response = await me.client.post("/api/subscriptions", json={"url": url})
    assert response.status_code == 422 and message in response.json()["detail"], response.text
    assert (await me.client.get("/api/subscriptions")).json() == []


async def test_subscribe_from_the_web_page(make_account, web: fakeweb.FakeWeb) -> None:
    link = '<link rel="alternate" type="application/rss+xml" href="{}">'
    web.add("http://show.test/", f"<html><head>{link.format('/feed.xml')}</head></html>")
    web.add("http://loop.test/", f"<html><head>{link.format('http://show.test/')}</head></html>")
    web.add(FEED, three_episodes())
    me = await make_account()
    refused = await me.client.post("/api/subscriptions", json={"url": "http://loop.test/"})
    assert refused.status_code == 422
    created = await me.client.post("/api/subscriptions", json={"url": "http://show.test/"})
    assert created.status_code == 201, created.text
    assert created.json()["feed"]["url"] == FEED


async def test_refresh_adds_updates_and_marks_gone(
    app: fastapi.FastAPI, make_account, web: fakeweb.FakeWeb
) -> None:
    web.add(FEED, three_episodes(), etag='"v1"')
    me = await make_account()
    sub = (await me.client.post("/api/subscriptions", json={"url": FEED, "start": "beginning"})).json()

    # Nothing changed: the server answers 304 to our If-None-Match, and nothing is rewritten.
    await jobs.refresh_due_feeds(app.state.sessionmaker, app.state.http, conftest.days(-1))
    assert web.requests[-1][2].get("if-none-match") == '"v1"'

    web.add(
        FEED,
        feeds.rss(
            feeds.item("Ep 4", guid="g4", date=feeds.day(4), url="http://cdn.test/4.mp3"),
            feeds.item(
                "Ep 3 (fixed title)", guid="g3", date=feeds.day(3), url="http://cdn.test/3.mp3?ad=xyz"
            ),
            feeds.item("Ep 2", guid="g2", date=feeds.day(2), url="http://cdn.test/2.mp3"),
        ),
        etag='"v2"',
    )
    await jobs.refresh_due_feeds(app.state.sessionmaker, app.state.http, conftest.days(-1))
    episodes = (await me.client.get(f"/api/subscriptions/{sub['id']}/episodes")).json()
    assert [(e["title"], e["gone_from_feed"]) for e in episodes] == [
        ("Ep 1", True),  # pruned from the feed, kept by us
        ("Ep 2", False),
        ("Ep 3 (fixed title)", False),
        ("Ep 4", False),
    ]


async def test_refresh_follows_permanent_moves_and_records_errors(
    app: fastapi.FastAPI, make_account, web: fakeweb.FakeWeb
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


async def test_temporary_redirect_keeps_the_url(make_account, web: fakeweb.FakeWeb) -> None:
    web.add(FEED, status=302, location="http://cdn-feeds.test/x.xml")
    web.add("http://cdn-feeds.test/x.xml", three_episodes())
    me = await make_account()
    sub = (await me.client.post("/api/subscriptions", json={"url": FEED})).json()
    assert sub["feed"]["url"] == FEED


async def test_order_and_move(make_account, web: fakeweb.FakeWeb) -> None:
    me = await make_account()
    ids = []
    for name in "abc":
        web.add(f"http://{name}.test/feed.xml", feeds.rss(title=f"Show {name}"))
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

    assert (await me.client.delete(f"/api/subscriptions/{ids[1]}")).status_code == 204
    assert titles((await me.client.get("/api/subscriptions")).json()) == ["a", "c"]


async def test_playback_settings(make_account, web: fakeweb.FakeWeb) -> None:
    web.add(FEED, three_episodes())
    me = await make_account()
    sub = (await me.client.post("/api/subscriptions", json={"url": FEED})).json()
    path = f"/api/subscriptions/{sub['id']}"
    await me.client.patch(path, json={"trim_start_s": 30, "speed": 1.5})
    item = (await me.client.get("/api/stack")).json()["items"][0]
    assert (item["trim_start_s"], item["trim_end_s"], item["speed"]) == (30, 0, 1.5)
    patched = (await me.client.patch(path, json={"speed": None})).json()
    assert patched["speed"] is None and patched["trim_start_s"] == 30
    assert (await me.client.patch(path, json={"speed": 9})).status_code == 422
