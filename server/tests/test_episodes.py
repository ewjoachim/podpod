"""Episode state and the stack, through the API."""

import datetime as dt

import fastapi
import httpx
import pytest
from podpod import models
from podpod.api import episodes

from . import fakeweb, feeds

pytestmark = pytest.mark.anyio


@pytest.fixture
def web(web: fakeweb.FakeWeb) -> fakeweb.FakeWeb:
    for show in "ab":
        episodes = [
            feeds.item(
                f"{show}{n}", guid=f"{show}{n}", date=feeds.day(n), url=f"http://cdn.test/{show}{n}.mp3"
            )
            for n in (3, 2, 1)
        ]
        video = feeds.item(
            f"{show}v", guid="v", date=feeds.day(4), url="http://cdn.test/v.mp4", mime="video/mp4"
        )
        web.add(f"http://{show}.test/feed.xml", feeds.rss(video, *episodes, title=f"Show {show}"))
    return web


def ago(minutes: float) -> str:
    return (dt.datetime.now(dt.UTC) - dt.timedelta(minutes=minutes)).isoformat()


class Listener:
    a: str
    b: str

    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client
        self.items: dict[str, dict] = {}

    async def subscribe(self, show: str) -> str:
        body = {"url": f"http://{show}.test/feed.xml", "start": "beginning"}
        return (await self.client.post("/api/subscriptions", json=body)).json()["id"]

    async def stack(self) -> list[str]:
        self.items = {i["title"]: i for i in (await self.client.get("/api/stack")).json()["items"]}
        return list(self.items)

    async def patch(self, title: str, minutes_ago: float = 0, **body) -> dict:
        path = f"/api/episodes/{self.items[title]['episode_id']}/state"
        response = await self.client.patch(path, json={"at": ago(minutes_ago)} | body)
        assert response.status_code == 200, response.text
        return response.json()


@pytest.fixture
async def me(make_account, web: fakeweb.FakeWeb) -> Listener:
    listener = Listener((await make_account()).client)
    listener.a, listener.b = await listener.subscribe("a"), await listener.subscribe("b")
    await listener.stack()
    return listener


async def test_stack_follows_listening(me: Listener) -> None:
    assert await me.stack() == ["a1", "a2", "a3", "b1", "b2", "b3"]
    assert me.items["a1"]["show_title"] == "Show a" and me.items["a1"]["section"] == "new"

    await me.patch("b1", 3, position_s=400, listened_s=400)
    assert await me.stack() == ["b1", "b2", "b3", "a1", "a2", "a3"]
    assert me.items["b1"]["position_s"] == 400 and me.items["b1"]["section"] == "current"

    await me.patch("b1", 2, status="completed")
    assert await me.stack() == ["b2", "b3", "a1", "a2", "a3"]

    await me.client.patch(f"/api/subscriptions/{me.b}", json={"paused": True})
    assert await me.stack() == ["a1", "a2", "a3"]


async def test_play_next(me: Listener) -> None:
    await me.patch("a1", 3, position_s=400, listened_s=400)
    await me.patch("b2", 2, play_next=True)
    assert await me.stack() == ["a1", "b2", "b1", "b3", "a2", "a3"]
    assert me.items["b2"]["section"] == "next"
    await me.patch("b2", 1, play_next=False)
    assert await me.stack() == ["a1", "a2", "a3", "b1", "b2", "b3"]


async def test_latest_position_wins_and_replays_are_harmless(me: Listener) -> None:
    await me.patch("a1", 5, position_s=500, listened_s=300)
    late = await me.patch("a1", 10, position_s=100, listened_s=90)
    assert late == {"position_s": 500, "listened_s": 300, "status": "open"}
    ahead = await me.patch("a1", -60 * 24, position_s=600)
    assert ahead["position_s"] == 600
    assert (await me.patch("a1", position_s=700))["position_s"] == 700  # a fast clock doesn't stick


async def test_undo(me: Listener) -> None:
    await me.patch("a1", 9, position_s=100, listened_s=100)
    assert (await me.patch("a1", 8, status="played"))["status"] == "played"
    assert "a1" not in await me.stack()
    me.items["a1"] = {
        "episode_id": (await me.client.get(f"/api/subscriptions/{me.a}/episodes")).json()[0]["id"]
    }
    undone = await me.patch("a1", 7, status="open")
    assert undone == {"position_s": 100, "listened_s": 100, "status": "open"}  # picks up where it was

    await me.patch("a1", 6, status="completed")
    episodes = (await me.client.get(f"/api/subscriptions/{me.a}/episodes")).json()
    assert [(e["title"], e["status"]) for e in episodes[:2]] == [("a1", "completed"), ("a2", "open")]
    undone = await me.patch("a1", 5, status="open")
    assert undone == {"position_s": 0, "listened_s": 0, "status": "open"}  # starts over


async def test_state_is_private(me: Listener, make_account) -> None:
    await me.patch("a1", position_s=100, listened_s=100)
    path = f"/api/episodes/{me.items['a1']['episode_id']}/state"
    other = Listener((await make_account()).client)
    assert (await other.client.patch(path, json={"at": ago(0), "position_s": 1})).status_code == 404
    await other.subscribe("a")
    await other.stack()
    assert other.items["a1"]["position_s"] == 0


async def test_history_survives_unsubscribing(me: Listener) -> None:
    await me.patch("a1", status="completed")
    await me.client.delete(f"/api/subscriptions/{me.a}")
    assert await me.stack() == ["b1", "b2", "b3"]
    await me.subscribe("a")
    assert "a1" not in await me.stack()


async def test_limit(me: Listener) -> None:
    out = (await me.client.get("/api/stack", params={"limit": 2})).json()
    assert len(out["items"]) == 2 and out["total"] == 6


async def test_series_play_together(me: Listener, web: fakeweb.FakeWeb) -> None:
    episodes = [("Rome 1/2", 1), ("Oslo", 2), ("Rome 2/2", 3)]
    web.add(
        "http://c.test/feed.xml",
        feeds.rss(
            *(
                feeds.item(t, guid=t, date=feeds.day(n), url=f"http://cdn.test/c{n}.mp3")
                for t, n in reversed(episodes)
            )
        ),
    )
    await me.subscribe("c")
    assert (await me.stack())[-3:] == ["Rome 1/2", "Rome 2/2", "Oslo"]


async def test_search(me: Listener, web: fakeweb.FakeWeb, app: fastapi.FastAPI) -> None:
    class Directory:
        async def get(self, url: str, params: dict[str, str]) -> httpx.Response:
            self.params = params
            results = [
                {"collectionName": "Rome", "artistName": "Someone", "feedUrl": "http://rome.test/f"},
                {"collectionName": "Apple only"},
            ]
            return httpx.Response(200, json={"results": results}, request=httpx.Request("GET", url))

    real, app.state.http = app.state.http, Directory()
    try:
        response = await me.client.get("/api/search", params={"q": "ro me", "country": "FR"})
        assert app.state.http.params["term"] == "ro me" and app.state.http.params["country"] == "FR"
    finally:
        app.state.http = real
    assert [r["title"] for r in response.json()] == ["Rome"]


NOW = dt.datetime(2026, 1, 1, 12, tzinfo=dt.UTC)


def patched(*patches: tuple[float, dict]) -> models.EpisodeState:
    """The state after patches made some minutes before NOW, in the order they arrive."""
    state = models.EpisodeState(position_s=0, listened_s=0)
    for minutes_ago, fields in patches:
        at = NOW - dt.timedelta(minutes=minutes_ago)
        episodes.apply_patch(state, episodes.StatePatch(at=at, **fields), now=NOW)
    return state


def test_the_latest_position_wins_whatever_the_order() -> None:
    early, late = (10, {"position_s": 100}), (5, {"position_s": 500})
    assert patched(early, late).position_s == patched(late, early).position_s == 500


def test_listening_time_never_goes_down() -> None:
    assert patched((5, {"listened_s": 300}), (1, {"listened_s": 90})).listened_s == 300


def test_a_clock_that_is_ahead_does_not_win_forever() -> None:
    state = patched((-60, {"status": "played"}), (0, {"status": "open"}))
    assert (state.status, state.status_at) == (None, NOW)


@pytest.mark.parametrize(("status", "position_s"), [("completed", 0), ("played", 500)])
def test_reopening_starts_over_only_after_finishing(status: str, position_s: float) -> None:
    state = patched((3, {"position_s": 500}), (2, {"status": status}), (1, {"status": "open"}))
    assert (state.status, state.position_s) == (None, position_s)


async def test_episode_details(me: Listener, web: fakeweb.FakeWeb, make_account) -> None:
    extra = "<itunes:image href='http://cdn.test/d.jpg'/><description>Hello\nyou</description>"
    item = feeds.item("d1", guid="d1", date=feeds.day(1), url="http://cdn.test/d1.mp3", extra=extra)
    web.add("http://d.test/feed.xml", feeds.rss(item, title="Show d"))
    subscription_id = await me.subscribe("d")
    await me.stack()
    assert me.items["d1"]["image_url"] == "http://cdn.test/d.jpg"
    await me.patch("d1", position_s=12, status="played")
    path = f"/api/episodes/{me.items['d1']['episode_id']}"
    details = (await me.client.get(path)).json()
    assert details["description_html"] == "Hello<br>you"
    assert (details["show_title"], details["subscription_id"]) == ("Show d", subscription_id)
    assert (details["status"], details["position_s"]) == ("played", 12)
    bob = await make_account()
    assert (await bob.client.get(path)).status_code == 404


async def test_series_made_by_hand(me: Listener, make_account) -> None:
    path = f"/api/subscriptions/{me.a}"
    await me.client.patch(path, json={"pivot_at": feeds.day(9).isoformat()})

    async def listed() -> list[tuple[str, int | None, int | None]]:
        episodes = (await me.client.get(f"{path}/episodes")).json()
        me.items = {e["title"]: e for e in episodes}
        return [(e["title"], e["part_index"], e["part_total"]) for e in episodes if not e["is_video"]]

    assert await listed() == [("a3", None, None), ("a2", None, None), ("a1", None, None)]
    ids = [me.items[t]["id"] for t in ("a3", "a1")]
    made = await me.client.put(f"{path}/series", json={"episode_ids": ids, "together": True})
    assert made.status_code == 204
    assert await listed() == [("a1", 1, 2), ("a3", 2, 2), ("a2", None, None)]
    assert me.items["a1"]["series"] == me.items["a3"]["series"] != me.items["a2"]["series"]
    assert [t for t in await me.stack() if t[0] == "a"] == ["a1", "a3", "a2"]

    pivot = {"pivot_at": feeds.day(3).isoformat()}
    assert (await me.client.patch(path, json=pivot)).json()["following_count"] == 2

    await me.client.put(f"{path}/series", json={"episode_ids": ids, "together": False})
    assert await listed() == [("a3", None, None), ("a2", None, None), ("a1", None, None)]

    bob = await make_account()
    body = {"episode_ids": ids, "together": True}
    assert (await bob.client.put(f"{path}/series", json=body)).status_code == 404
    assert (await me.client.put(f"/api/subscriptions/{me.b}/series", json=body)).status_code == 404


async def test_a_series_found_by_its_titles_can_be_split(me: Listener, web: fakeweb.FakeWeb) -> None:
    items = [
        feeds.item(t, guid=t, date=feeds.day(n), url=f"http://cdn.test/c{n}.mp3")
        for t, n in (("Rome 2/2", 3), ("Oslo", 2), ("Rome 1/2", 1))
    ]
    web.add("http://c.test/feed.xml", feeds.rss(*items))
    subscription_id = await me.subscribe("c")
    path = f"/api/subscriptions/{subscription_id}"
    episodes = (await me.client.get(f"{path}/episodes")).json()
    assert [e["title"] for e in episodes] == ["Rome 1/2", "Rome 2/2", "Oslo"]
    ids = [e["id"] for e in episodes if e["series"]]
    await me.client.put(f"{path}/series", json={"episode_ids": ids, "together": False})
    await me.client.post(f"{path}/refresh")
    episodes = (await me.client.get(f"{path}/episodes")).json()
    assert [(e["title"], e["part_index"]) for e in episodes] == [
        ("Rome 1/2", None),
        ("Oslo", None),
        ("Rome 2/2", None),
    ]
