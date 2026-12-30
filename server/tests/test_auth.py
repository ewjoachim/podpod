"""Sign-in rules: invite-only account creation, identity = (issuer, subject)."""

import fastapi
import pytest
import sqlalchemy as sa
from podpod import db, models, settings
from podpod.auth import invites, login

from . import conftest

pytestmark = pytest.mark.anyio

ALICE = login.Claims(
    issuer="https://idp.test",
    subject="alice",
    email="alice@example.org",
    email_verified=True,
    name="Alice",
)


async def _invite(app: fastapi.FastAPI, settings: settings.Settings, **kwargs: object) -> str:
    async with db.session_scope(app.state.sessionmaker) as session:
        _, url = await invites.create_invite(session, settings, created_by=None, **kwargs)  # ty: ignore[invalid-argument-type]
    return url.rsplit("/", 1)[1]


async def _login(
    app: fastapi.FastAPI, claims: login.Claims, token: str | None
) -> models.User | login.LoginError:
    async with db.session_scope(app.state.sessionmaker) as session:
        return await login.resolve_login(session, claims, token)


async def _user_count(app: fastapi.FastAPI) -> int:
    async with db.session_scope(app.state.sessionmaker) as session:
        return await session.scalar(sa.select(sa.func.count()).select_from(models.User)) or 0


async def test_unknown_identity_without_invite_creates_nothing(app: fastapi.FastAPI) -> None:
    assert await _login(app, ALICE, None) is login.LoginError.INVITE_REQUIRED
    assert await _login(app, ALICE, "not-a-real-token") is login.LoginError.INVITE_REQUIRED
    assert await _user_count(app) == 0


async def test_invite_creates_account_once(app: fastapi.FastAPI, settings: settings.Settings) -> None:
    token = await _invite(app, settings, grants_admin=True)
    user = await _login(app, ALICE, token)
    assert isinstance(user, models.User)
    assert user.is_admin and user.email == "alice@example.org"

    bob = login.Claims(issuer="https://idp.test", subject="bob")
    assert await _login(app, bob, token) is login.LoginError.INVITE_REQUIRED  # single use
    assert await _user_count(app) == 1


async def test_returning_user_needs_no_invite(app: fastapi.FastAPI, settings: settings.Settings) -> None:
    first = await _login(app, ALICE, await _invite(app, settings))
    again = await _login(app, ALICE, None)
    assert isinstance(first, models.User) and isinstance(again, models.User)
    assert again.id == first.id


async def test_invite_is_ignored_for_a_returning_user(
    app: fastapi.FastAPI, settings: settings.Settings
) -> None:
    await _login(app, ALICE, await _invite(app, settings))
    spare = await _invite(app, settings)
    await _login(app, ALICE, spare)
    # Alice signing in through someone else's link must not burn it.
    assert isinstance(
        await _login(app, login.Claims(issuer="https://idp.test", subject="bob"), spare), models.User
    )


async def test_same_email_at_another_issuer_is_not_linked(
    app: fastapi.FastAPI, settings: settings.Settings
) -> None:
    await _login(app, ALICE, await _invite(app, settings))
    impostor = login.Claims(
        issuer="https://other-idp.test",
        subject="x",
        email="alice@example.org",
        email_verified=True,
    )
    assert await _login(app, impostor, None) is login.LoginError.INVITE_REQUIRED


async def test_disabled_user_cannot_sign_in(app: fastapi.FastAPI, settings: settings.Settings) -> None:
    user = await _login(app, ALICE, await _invite(app, settings))
    assert isinstance(user, models.User)
    async with db.session_scope(app.state.sessionmaker) as session:
        (await session.get_one(models.User, user.id)).disabled_at = db.utcnow()
    assert await _login(app, ALICE, None) is login.LoginError.ACCOUNT_DISABLED


async def test_expired_and_revoked_invites_are_refused(
    app: fastapi.FastAPI, settings: settings.Settings
) -> None:
    async with db.session_scope(app.state.sessionmaker) as session:
        expired, url1 = await invites.create_invite(session, settings, created_by=None)
        revoked, url2 = await invites.create_invite(session, settings, created_by=None)
        expired.expires_at = db.utcnow() - conftest.days(1)
        revoked.revoked_at = db.utcnow()
    for url in (url1, url2):
        assert await _login(app, ALICE, url.rsplit("/", 1)[1]) is login.LoginError.INVITE_REQUIRED


async def test_only_the_hash_of_tokens_is_stored(app: fastapi.FastAPI, settings: settings.Settings) -> None:
    token = await _invite(app, settings)
    async with db.session_scope(app.state.sessionmaker) as session:
        raw = await (await session.connection()).exec_driver_sql("SELECT token_hash FROM invite")
        stored = [row[0] for row in raw]
    assert token not in stored and len(stored[0]) == 64


async def test_identity_details_are_refreshed(app: fastapi.FastAPI, settings: settings.Settings) -> None:
    await _login(app, ALICE, await _invite(app, settings))
    await _login(
        app,
        login.Claims(issuer=ALICE.issuer, subject=ALICE.subject, email="new@example.org"),
        None,
    )
    async with db.session_scope(app.state.sessionmaker) as session:
        identity = await session.scalar(sa.select(models.Identity))
    assert identity is not None and identity.email == "new@example.org"
