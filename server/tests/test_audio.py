import asyncio
import collections.abc
import os

import fastapi
import pytest
from podpod import audio, jobs
from podpod.net import guard

from . import conftest, fakeweb, feeds

pytestmark = pytest.mark.anyio

SOUND = bytes(range(256)) * 40


@pytest.fixture
async def web(app: fastapi.FastAPI) -> collections.abc.AsyncIterator[fakeweb.FakeWeb]:
    async with fakeweb.FakeWeb() as fake:
        await app.state.http.aclose()
        app.state.http = guard.make_client(fake.backend())
        app.state.audio = audio.AudioStore(
            app.state.settings.audio_dir, app.state.sessionmaker, app.state.http
        )
        episodes = [
            feeds.item(
                f"e{n}",
                guid=f"e{n}",
                date=feeds.day(n),
                url=f"http://cdn.test/{n}.mp3?t=x",
                duration="1:30:00",
            )
            for n in range(1, 6)
        ]
        fake.add("http://show.test/feed.xml", feeds.rss(*episodes))
        for n in range(1, 6):
            fake.add(f"http://cdn.test/{n}.mp3?t=x", SOUND, content_type="audio/mpeg")
        yield fake


async def subscribe(account: conftest.Account) -> list[str]:
    body = {"url": "http://show.test/feed.xml", "start": "beginning"}
    sub = (await account.client.post("/api/subscriptions", json=body)).json()
    return [e["id"] for e in (await account.client.get(f"/api/subscriptions/{sub['id']}/episodes")).json()]


def fetched(web: fakeweb.FakeWeb) -> list[str]:
    return [path for host, path, _ in web.requests if host == "cdn.test"]


async def test_audio_is_downloaded_once_and_supports_ranges(make_account, web: fakeweb.FakeWeb) -> None:
    me = await make_account()
    path = f"/api/episodes/{(await subscribe(me))[0]}/audio"
    first, second = await asyncio.gather(me.client.get(path), me.client.get(path))
    assert first.content == second.content == SOUND
    assert first.headers["content-type"] == "audio/mpeg"
    part = await me.client.get(path, headers={"Range": "bytes=100-199"})
    assert part.status_code == 206 and part.content == SOUND[100:200]
    assert part.headers["etag"] == first.headers["etag"]
    assert len(fetched(web)) == 1


async def test_audio_is_for_subscribers(make_account, web: fakeweb.FakeWeb) -> None:
    me, other = await make_account(), await make_account()
    path = f"/api/episodes/{(await subscribe(me))[0]}/audio"
    assert (await other.client.get(path)).status_code == 404
    other.client.cookies.clear()
    assert (await other.client.get(path)).status_code == 401


@pytest.mark.parametrize(
    ("route", "message"),
    [
        ({"status": 404}, "HTTP 404"),
        ({"body": "<html>", "content_type": "text/html"}, "web page"),
        ({"status": 302, "location": "http://127.0.0.1/x"}, "non-public"),
    ],
)
async def test_failed_download(
    app: fastapi.FastAPI, make_account, web: fakeweb.FakeWeb, route: dict, message: str
) -> None:
    me = await make_account()
    episode = (await subscribe(me))[0]
    web.add("http://cdn.test/1.mp3?t=x", **route)
    response = await me.client.get(f"/api/episodes/{episode}/audio")
    assert response.status_code == 502 and message in response.json()["detail"]
    assert list(app.state.settings.audio_dir.iterdir()) == []


async def test_prefetch_and_eviction(app: fastapi.FastAPI, make_account, web: fakeweb.FakeWeb) -> None:
    me = await make_account()
    ids = await subscribe(me)
    store: audio.AudioStore = app.state.audio

    async def tick() -> list[int]:
        await jobs.prefetch_audio(app.state.sessionmaker, store)
        return [n for n, i in enumerate(ids, start=1) if store.path(i).exists()]

    assert await tick() == [1, 2]  # 3 h ahead
    for n, (episode, body) in enumerate([(ids[0], {"listened_s": 60}), (ids[1], {"status": "completed"})]):
        at = f"2026-12-0{n + 1}T00:00:00Z"
        await me.client.patch(f"/api/episodes/{episode}/state", json={"at": at} | body)
    assert await tick() == [1, 2, 3]  # finished, but used recently
    for episode in ids[:3]:
        if store.path(episode).exists():
            os.utime(store.path(episode), (0, store.path(episode).stat().st_mtime))
    assert await tick() == [1, 3]


async def test_failed_prefetch_is_not_retried_at_once(
    app: fastapi.FastAPI, make_account, web: fakeweb.FakeWeb
) -> None:
    await subscribe(await make_account())
    web.add("http://cdn.test/1.mp3?t=x", status=500)
    for _ in range(2):
        await jobs.prefetch_audio(app.state.sessionmaker, app.state.audio)
    assert fetched(web) == ["/1.mp3?t=x", "/2.mp3?t=x"]
