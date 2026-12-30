import collections.abc
import dataclasses
import datetime as dt
import pathlib
from typing import Any

import asgi_lifespan
import fastapi
import httpx
import podpod.settings
import pytest
from podpod import audio, db, main, migrate, models
from podpod.auth import invites, login, sessions
from podpod.net import guard
from starlette import requests, responses

from . import fakeweb

PUBLIC_URL = "https://podpod.test"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def settings(tmp_path: pathlib.Path) -> podpod.settings.Settings:
    path = tmp_path / "podpod.db"
    migrate.upgrade(path)  # the schema under test is the one the migrations build
    return podpod.settings.Settings(
        secret_key="test-secret",
        database_path=path,
        audio_dir=tmp_path / "audio",
        public_url=PUBLIC_URL,
        background_jobs=False,  # tests drive refreshes directly
        oidc_providers=[
            podpod.settings.OIDCProvider(
                name="google",
                label="Google",
                issuer="https://idp.test",
                client_id="cid",
            )
        ],
    )


class FakeOIDCClient:
    """Stands in for Authlib's client: the provider round-trip is Authlib's job, not ours."""

    def __init__(self) -> None:
        self.userinfo: dict[str, Any] = {}
        self.error: Exception | None = None

    async def authorize_redirect(
        self, request: requests.Request, redirect_uri: str
    ) -> responses.RedirectResponse:
        request.session["state"] = "s"  # Authlib stores its transaction in the session too
        return responses.RedirectResponse(
            f"https://idp.test/authorize?redirect_uri={redirect_uri}", status_code=302
        )

    async def authorize_access_token(self, request: requests.Request) -> dict[str, Any]:
        assert request.session.get("state") == "s", "login transaction cookie lost"
        if self.error is not None:
            raise self.error
        return {"userinfo": self.userinfo}


class FakeOAuth:
    def __init__(self) -> None:
        self.client = FakeOIDCClient()

    def create_client(self, name: str) -> FakeOIDCClient | None:
        return self.client if name == "google" else None


@pytest.fixture
async def app(settings: podpod.settings.Settings) -> collections.abc.AsyncIterator[fastapi.FastAPI]:
    app = main.create_app(settings)
    app.state.oauth = FakeOAuth()
    async with asgi_lifespan.LifespanManager(app):
        yield app


def make_client(app: fastapi.FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=PUBLIC_URL,
        headers={"Origin": PUBLIC_URL},
    )


@pytest.fixture
async def client(app: fastapi.FastAPI) -> collections.abc.AsyncIterator[httpx.AsyncClient]:
    async with make_client(app) as c:
        yield c


@dataclasses.dataclass
class Account:
    user: models.User
    client: httpx.AsyncClient


@pytest.fixture
async def make_account(app: fastapi.FastAPI, settings: podpod.settings.Settings):
    """Create a user through the real invite path and return a signed-in client for them."""
    clients: list[httpx.AsyncClient] = []
    counter = iter(range(1000))

    async def _make(*, admin: bool = False) -> Account:
        n = next(counter)
        async with db.session_scope(app.state.sessionmaker) as session:
            _, url = await invites.create_invite(session, settings, created_by=None, grants_admin=admin)
            claims = login.Claims(
                issuer="https://idp.test",
                subject=f"sub-{n}",
                email=f"u{n}@example.org",
                name=f"User {n}",
            )
            user = await login.resolve_login(session, claims, url.rsplit("/", 1)[1])
            assert isinstance(user, models.User)
            token = await sessions.create_session(session, user, settings, "pytest")
        c = make_client(app)
        c.cookies.set(sessions.COOKIE_NAME, token)
        clients.append(c)
        return Account(user=user, client=c)

    yield _make
    for c in clients:
        await c.aclose()


@pytest.fixture
async def web(app: fastapi.FastAPI) -> collections.abc.AsyncIterator[fakeweb.FakeWeb]:
    """An empty fake internet, which the app's HTTP client talks to instead of the real one."""
    async with fakeweb.FakeWeb() as fake:
        await app.state.http.aclose()
        app.state.http = guard.make_client(fake.backend())
        app.state.audio = audio.AudioStore(
            app.state.settings.audio_dir, app.state.sessionmaker, app.state.http
        )
        yield fake


def days(n: float) -> dt.timedelta:
    return dt.timedelta(days=n)
