"""The real app, with a signed-in user and three fake podcasts to subscribe to, plus one with a series."""

import contextlib
import datetime as dt
import io
import wave

import fastapi
from podpod import db, main, models
from podpod.auth import tokens
from podpod.net import guard
from tests import fakeweb, feeds

SHOWS = ("tech", "story", "science")
TITLES = {show: [f"{show.title()} {n}" for n in (1, 2, 3, 4)] for show in SHOWS} | {
    "history": ["Rome 1/2", "Oslo", "Rome 2/2", "Paris"],
}
EPISODE_S = 50
NOTES = "<description><![CDATA[<p>About this <a href='http://notes.test/'>episode</a></p>]]></description>"
ABOUT = "<description>One show, told slowly. Every week we take one small question and follow it as far as it goes, with the people who know it best.</description>"
CATEGORY = '<itunes:category text="Music"><itunes:category text="Music History"/></itunes:category>'
SESSION_TOKEN = "browser-tests"


def _silence(seconds: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(1)
        file.setframerate(8000)
        file.writeframes(b"\x80" * 8000 * seconds)
    return out.getvalue()


def _add_podcasts(web: fakeweb.FakeWeb) -> None:
    sound, now = _silence(EPISODE_S), dt.datetime.now(dt.UTC)
    for show, titles in TITLES.items():
        episodes = [
            feeds.item(
                title,
                guid=f"{show}{n}",
                date=now - dt.timedelta(days=100 - n),
                url=f"http://cdn.test/{show}{n}.wav",
                mime="audio/wav",
                duration=str(EPISODE_S),
                extra=NOTES,
            )
            for n, title in reversed(list(enumerate(titles, 1)))
        ]
        web.add(f"http://{show}.test/feed.xml", feeds.rss(ABOUT, CATEGORY, *episodes, title=show.title()))
        for n in range(1, len(titles) + 1):
            web.add(f"http://cdn.test/{show}{n}.wav", sound, content_type="audio/wav")


async def _sign_in(app: fastapi.FastAPI) -> None:
    token_hash = tokens.hash_token(SESSION_TOKEN)
    async with db.session_scope(app.state.sessionmaker) as session:
        if await session.get(models.AuthSession, token_hash):  # the server was restarted
            return
        user = models.User(display_name="Browser")
        session.add_all([user, models.Category(name="Music History", french="Histoire de la musique")])
        await session.flush()
        expires_at = db.utcnow() + dt.timedelta(days=1)
        session.add(models.AuthSession(token_hash=token_hash, user_id=user.id, expires_at=expires_at))


def create_app() -> fastapi.FastAPI:
    app = main.create_app()
    lifespan = app.router.lifespan_context

    @contextlib.asynccontextmanager
    async def with_fakes(app: fastapi.FastAPI):
        async with fakeweb.FakeWeb() as web:
            _add_podcasts(web)
            app.state.http = guard.make_client(web.backend())
            async with lifespan(app):
                await _sign_in(app)
                yield

    app.router.lifespan_context = with_fakes
    return app
