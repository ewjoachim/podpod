"""Episode state and the stack, through the API."""

import collections.abc
import datetime as dt

import fastapi
import httpx
import pytest
from podpod.net import guard

from . import fakeweb, feeds

pytestmark = pytest.mark.anyio


@pytest.fixture
async def web(app: fastapi.FastAPI) -> collections.abc.AsyncIterator[fakeweb.FakeWeb]:
    async with fakeweb.FakeWeb() as fake:
        await app.state.http.aclose()
        app.state.http = guard.make_client(fake.backend())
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
            fake.add(f"http://{show}.test/feed.xml", feeds.rss(video, *episodes, title=f"Show {show}"))
        yield fake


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


async def test_latest_position_wins_and_replays_are_harmless(me: Listener) -> None:
    await me.patch("a1", 5, position_s=500, listened_s=300)
    late = await me.patch("a1", 10, position_s=100, listened_s=90)
    assert late == {"position_s": 500, "listened_s": 300, "status": "open"}
    ahead = await me.patch("a1", -60 * 24, position_s=600)
    assert ahead["position_s"] == 600
    assert (await me.patch("a1", position_s=700))["position_s"] == 700  # a fast clock doesn't stick


async def test_undo(me: Listener) -> None:
    await me.patch("a1", 9, position_s=100, listened_s=100)
    assert (await me.patch("a1", 8, status="dismissed"))["status"] == "dismissed"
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
