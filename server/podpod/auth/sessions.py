"""Signed-in sessions: a random cookie value whose hash is a row in the ``session`` table."""

import datetime as dt
from typing import Annotated

import fastapi
import sqlalchemy as sa
from sqlalchemy import orm
from sqlalchemy.ext import asyncio as sa_asyncio

from podpod import db, deps, models, settings
from podpod.auth import tokens

COOKIE_NAME = "podpod_session"
# Sliding expiry: a session used at least every `session_days` never expires. The row (and the
# cookie) are refreshed at most once a day to avoid a write on every request.
RENEW_AFTER = dt.timedelta(days=1)


def set_session_cookie(response: fastapi.Response, token: str, config: settings.Settings) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=config.session_days * 86400,
        httponly=True,
        secure=config.secure_cookies,
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: fastapi.Response, config: settings.Settings) -> None:
    response.delete_cookie(
        COOKIE_NAME,
        path="/",
        secure=config.secure_cookies,
        httponly=True,
        samesite="lax",
    )


async def create_session(
    session: sa_asyncio.AsyncSession, user: models.User, config: settings.Settings, user_agent: str | None
) -> str:
    token = tokens.new_token()
    now = db.utcnow()
    session.add(
        models.AuthSession(
            token_hash=tokens.hash_token(token),
            user_id=user.id,
            created_at=now,
            last_used_at=now,
            expires_at=now + dt.timedelta(days=config.session_days),
            user_agent=(user_agent or "")[:300] or None,
        )
    )
    user.last_seen_at = now
    return token


async def end_session(session: sa_asyncio.AsyncSession, token: str | None) -> None:
    if token:
        await session.execute(
            sa.delete(models.AuthSession).where(models.AuthSession.token_hash == tokens.hash_token(token))
        )


async def end_all_sessions(session: sa_asyncio.AsyncSession, user_id: str) -> None:
    await session.execute(sa.delete(models.AuthSession).where(models.AuthSession.user_id == user_id))


async def optional_user(
    request: fastapi.Request, response: fastapi.Response, config: deps.SettingsDep
) -> models.User | None:
    """The signed-in user, looked up in a transaction of its own.

    Not the request's ``DB`` session: that one would then hold SQLite's write lock for the
    whole request, and endpoints that do slow work between short transactions (fetching a
    feed) would deadlock against themselves.
    """
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    async with db.session_scope(request.app.state.sessionmaker) as session:
        return await _session_user(session, response, config, token)


async def _session_user(
    session: sa_asyncio.AsyncSession, response: fastapi.Response, config: settings.Settings, token: str
) -> models.User | None:
    row = await session.scalar(
        sa.select(models.AuthSession)
        .options(orm.joinedload(models.AuthSession.user))
        .where(models.AuthSession.token_hash == tokens.hash_token(token))
    )
    if row is None:
        return None
    now = db.utcnow()
    if row.expires_at <= now:
        await session.delete(row)
        return None
    if row.user.disabled_at is not None:
        return None
    if now - row.last_used_at > RENEW_AFTER:
        row.last_used_at = now
        row.expires_at = now + dt.timedelta(days=config.session_days)
        row.user.last_seen_at = now
        set_session_cookie(response, token, config)
    return row.user


async def current_user(user: Annotated[models.User | None, fastapi.Depends(optional_user)]) -> models.User:
    if user is None:
        raise fastapi.HTTPException(fastapi.status.HTTP_401_UNAUTHORIZED, "not signed in")
    return user


async def admin_user(user: Annotated[models.User, fastapi.Depends(current_user)]) -> models.User:
    if not user.is_admin:
        raise fastapi.HTTPException(fastapi.status.HTTP_403_FORBIDDEN, "admins only")
    return user


CurrentUser = Annotated[models.User, fastapi.Depends(current_user)]
AdminUser = Annotated[models.User, fastapi.Depends(admin_user)]
