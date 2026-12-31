"""A podcast's details, before and after following it."""

import fastapi
import pytest
import sqlalchemy as sa
from podpod import db, models

from . import fakeweb, feeds

pytestmark = pytest.mark.anyio

FEED = "http://show.test/feed.xml"
PAGE = '<link rel="alternate" type="application/rss+xml" href="/feed.xml">'


async def test_details(app: fastapi.FastAPI, make_account, web: fakeweb.FakeWeb) -> None:
    episodes = [
        feeds.item(f"Ep {n}", guid=f"g{n}", date=feeds.day(n), url=f"http://cdn.test/{n}.mp3")
        for n in range(1, 8)
    ]
    about = """<description>All about it</description><itunes:category text="Music">
        <itunes:category text="Music History"/></itunes:category>"""
    web.add(FEED, feeds.rss(about, *episodes))
    web.add("http://show.test/", PAGE)
    async with db.session_scope(app.state.sessionmaker) as session:
        session.add(models.Category(name="Music History", french="Histoire de la musique"))
    me, other = await make_account(), await make_account()

    async def details(account, url: str = FEED) -> dict:
        response = await account.client.get("/api/podcasts", params={"url": url})
        assert response.status_code == 200, response.text
        return response.json()

    before = await details(me, "http://show.test/")
    assert before["feed_url"] == FEED and before["title"] == "Test Show" and before["author"] == "Someone"
    assert before["description_html"] == "All about it" and before["link"] == "https://show.test/"
    assert [ep["title"] for ep in before["latest"]] == ["Ep 7", "Ep 6", "Ep 5", "Ep 4", "Ep 3"]
    assert before["subscription_id"] is None
    assert before["categories"] == [{"name": "Music History", "french": "Histoire de la musique"}]
    async with db.session_scope(app.state.sessionmaker) as session:
        assert await session.scalar(sa.select(sa.func.count()).select_from(models.Feed)) == 0

    sub = (await me.client.post("/api/subscriptions", json={"url": FEED})).json()
    assert await details(me) == before | {"subscription_id": sub["id"]}
    assert await details(me, "http://show.test/") == before | {"subscription_id": sub["id"]}
    assert await details(other) == before


async def test_details_of_something_else(make_account, web: fakeweb.FakeWeb) -> None:
    web.add("http://show.test/", "<p>Nothing here</p>")
    me = await make_account()
    for url in ("http://show.test/", "http://show.test/missing", "javascript:alert(1)"):
        assert (await me.client.get("/api/podcasts", params={"url": url})).status_code == 422
