"""Sign-in rules: invite-only account creation, identity = (issuer, subject)."""

import pytest
from fastapi import FastAPI
from podpod.auth.invites import create_invite
from podpod.auth.login import Claims, LoginError, resolve_login
from podpod.db import session_scope, utcnow
from podpod.models import Identity, User
from podpod.settings import Settings
from sqlalchemy import func, select

from .conftest import days

pytestmark = pytest.mark.anyio

ALICE = Claims(
    issuer="https://idp.test",
    subject="alice",
    email="alice@example.org",
    email_verified=True,
    name="Alice",
)


async def _invite(app: FastAPI, settings: Settings, **kwargs: object) -> str:
    async with session_scope(app.state.sessionmaker) as db:
        _, url = await create_invite(db, settings, created_by=None, **kwargs)  # ty: ignore[invalid-argument-type]
    return url.rsplit("/", 1)[1]


async def _login(app: FastAPI, claims: Claims, token: str | None) -> User | LoginError:
    async with session_scope(app.state.sessionmaker) as db:
        return await resolve_login(db, claims, token)


async def _user_count(app: FastAPI) -> int:
    async with session_scope(app.state.sessionmaker) as db:
        return await db.scalar(select(func.count()).select_from(User)) or 0


async def test_unknown_identity_without_invite_creates_nothing(app: FastAPI) -> None:
    assert await _login(app, ALICE, None) is LoginError.INVITE_REQUIRED
    assert await _login(app, ALICE, "not-a-real-token") is LoginError.INVITE_REQUIRED
    assert await _user_count(app) == 0


async def test_invite_creates_account_once(app: FastAPI, settings: Settings) -> None:
    token = await _invite(app, settings, grants_admin=True)
    user = await _login(app, ALICE, token)
    assert isinstance(user, User)
    assert user.is_admin and user.email == "alice@example.org"

    bob = Claims(issuer="https://idp.test", subject="bob")
    assert await _login(app, bob, token) is LoginError.INVITE_REQUIRED  # single use
    assert await _user_count(app) == 1


async def test_returning_user_needs_no_invite(app: FastAPI, settings: Settings) -> None:
    first = await _login(app, ALICE, await _invite(app, settings))
    again = await _login(app, ALICE, None)
    assert isinstance(first, User) and isinstance(again, User)
    assert again.id == first.id


async def test_invite_is_ignored_for_a_returning_user(app: FastAPI, settings: Settings) -> None:
    await _login(app, ALICE, await _invite(app, settings))
    spare = await _invite(app, settings)
    await _login(app, ALICE, spare)
    # Alice signing in through someone else's link must not burn it.
    assert isinstance(await _login(app, Claims(issuer="https://idp.test", subject="bob"), spare), User)


async def test_same_email_at_another_issuer_is_not_linked(app: FastAPI, settings: Settings) -> None:
    await _login(app, ALICE, await _invite(app, settings))
    impostor = Claims(
        issuer="https://other-idp.test",
        subject="x",
        email="alice@example.org",
        email_verified=True,
    )
    assert await _login(app, impostor, None) is LoginError.INVITE_REQUIRED


async def test_disabled_user_cannot_sign_in(app: FastAPI, settings: Settings) -> None:
    user = await _login(app, ALICE, await _invite(app, settings))
    assert isinstance(user, User)
    async with session_scope(app.state.sessionmaker) as db:
        (await db.get_one(User, user.id)).disabled_at = utcnow()
    assert await _login(app, ALICE, None) is LoginError.ACCOUNT_DISABLED


async def test_expired_and_revoked_invites_are_refused(app: FastAPI, settings: Settings) -> None:
    async with session_scope(app.state.sessionmaker) as db:
        expired, url1 = await create_invite(db, settings, created_by=None)
        revoked, url2 = await create_invite(db, settings, created_by=None)
        expired.expires_at = utcnow() - days(1)
        revoked.revoked_at = utcnow()
    for url in (url1, url2):
        assert await _login(app, ALICE, url.rsplit("/", 1)[1]) is LoginError.INVITE_REQUIRED


async def test_only_the_hash_of_tokens_is_stored(app: FastAPI, settings: Settings) -> None:
    token = await _invite(app, settings)
    async with session_scope(app.state.sessionmaker) as db:
        raw = await (await db.connection()).exec_driver_sql("SELECT token_hash FROM invite")
        stored = [row[0] for row in raw]
    assert token not in stored and len(stored[0]) == 64


async def test_identity_details_are_refreshed(app: FastAPI, settings: Settings) -> None:
    await _login(app, ALICE, await _invite(app, settings))
    await _login(
        app,
        Claims(issuer=ALICE.issuer, subject=ALICE.subject, email="new@example.org"),
        None,
    )
    async with session_scope(app.state.sessionmaker) as db:
        identity = await db.scalar(select(Identity))
    assert identity is not None and identity.email == "new@example.org"
