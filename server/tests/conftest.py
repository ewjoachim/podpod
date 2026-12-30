import datetime as dt
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from asgi_lifespan import LifespanManager
from fastapi import FastAPI
from podpod.auth.invites import create_invite
from podpod.auth.login import Claims, resolve_login
from podpod.auth.sessions import COOKIE_NAME, create_session
from podpod.db import session_scope
from podpod.main import create_app
from podpod.migrate import upgrade
from podpod.models import User
from podpod.settings import OIDCProvider, Settings
from starlette.requests import Request
from starlette.responses import RedirectResponse

PUBLIC_URL = "https://podpod.test"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    db = tmp_path / "podpod.db"
    upgrade(db)  # the schema under test is the one the migrations build
    return Settings(
        secret_key="test-secret",
        database_path=db,
        audio_dir=tmp_path / "audio",
        public_url=PUBLIC_URL,
        background_jobs=False,  # tests drive refreshes directly
        oidc_providers=[
            OIDCProvider(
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

    async def authorize_redirect(self, request: Request, redirect_uri: str) -> RedirectResponse:
        request.session["state"] = "s"  # Authlib stores its transaction in the session too
        return RedirectResponse(f"https://idp.test/authorize?redirect_uri={redirect_uri}", status_code=302)

    async def authorize_access_token(self, request: Request) -> dict[str, Any]:
        assert request.session.get("state") == "s", "login transaction cookie lost"
        return {"userinfo": self.userinfo}


class FakeOAuth:
    def __init__(self) -> None:
        self.client = FakeOIDCClient()

    def create_client(self, name: str) -> FakeOIDCClient | None:
        return self.client if name == "google" else None


@pytest.fixture
async def app(settings: Settings) -> AsyncIterator[FastAPI]:
    app = create_app(settings)
    app.state.oauth = FakeOAuth()
    async with LifespanManager(app):
        yield app


def make_client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=PUBLIC_URL,
        headers={"Origin": PUBLIC_URL},
    )


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with make_client(app) as c:
        yield c


@dataclass
class Account:
    user: User
    client: httpx.AsyncClient


@pytest.fixture
async def make_account(app: FastAPI, settings: Settings):
    """Create a user through the real invite path and return a signed-in client for them."""
    clients: list[httpx.AsyncClient] = []
    counter = iter(range(1000))

    async def _make(*, admin: bool = False) -> Account:
        n = next(counter)
        async with session_scope(app.state.sessionmaker) as db:
            _, url = await create_invite(db, settings, created_by=None, grants_admin=admin)
            claims = Claims(
                issuer="https://idp.test",
                subject=f"sub-{n}",
                email=f"u{n}@example.org",
                name=f"User {n}",
            )
            user = await resolve_login(db, claims, url.rsplit("/", 1)[1])
            assert isinstance(user, User)
            token = await create_session(db, user, settings, "pytest")
        c = make_client(app)
        c.cookies.set(COOKIE_NAME, token)
        clients.append(c)
        return Account(user=user, client=c)

    yield _make
    for c in clients:
        await c.aclose()


def days(n: float) -> dt.timedelta:
    return dt.timedelta(days=n)
