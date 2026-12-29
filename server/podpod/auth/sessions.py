"""Signed-in sessions: a random cookie value whose hash is a row in the ``session`` table."""

import datetime as dt
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from podpod.auth.tokens import hash_token, new_token
from podpod.db import session_scope, utcnow
from podpod.deps import SettingsDep
from podpod.models import AuthSession, User
from podpod.settings import Settings

COOKIE_NAME = "podpod_session"
# Sliding expiry: a session used at least every `session_days` never expires. The row (and the
# cookie) are refreshed at most once a day to avoid a write on every request.
RENEW_AFTER = dt.timedelta(days=1)


def set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=settings.session_days * 86400,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        COOKIE_NAME,
        path="/",
        secure=settings.secure_cookies,
        httponly=True,
        samesite="lax",
    )


async def create_session(db: AsyncSession, user: User, settings: Settings, user_agent: str | None) -> str:
    token = new_token()
    now = utcnow()
    db.add(
        AuthSession(
            token_hash=hash_token(token),
            user_id=user.id,
            created_at=now,
            last_used_at=now,
            expires_at=now + dt.timedelta(days=settings.session_days),
            user_agent=(user_agent or "")[:300] or None,
        )
    )
    user.last_seen_at = now
    return token


async def end_session(db: AsyncSession, token: str | None) -> None:
    if token:
        await db.execute(delete(AuthSession).where(AuthSession.token_hash == hash_token(token)))


async def end_all_sessions(db: AsyncSession, user_id: str) -> None:
    await db.execute(delete(AuthSession).where(AuthSession.user_id == user_id))


async def optional_user(request: Request, response: Response, settings: SettingsDep) -> User | None:
    """The signed-in user, looked up in a transaction of its own.

    Not the request's ``DB`` session: that one would then hold SQLite's write lock for the
    whole request, and endpoints that do slow work between short transactions (fetching a
    feed) would deadlock against themselves.
    """
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    async with session_scope(request.app.state.sessionmaker) as db:
        return await _session_user(db, response, settings, token)


async def _session_user(db: AsyncSession, response: Response, settings: Settings, token: str) -> User | None:
    row = await db.scalar(
        select(AuthSession)
        .options(joinedload(AuthSession.user))
        .where(AuthSession.token_hash == hash_token(token))
    )
    if row is None:
        return None
    now = utcnow()
    if row.expires_at <= now:
        await db.delete(row)
        return None
    if row.user.disabled_at is not None:
        return None
    if now - row.last_used_at > RENEW_AFTER:
        row.last_used_at = now
        row.expires_at = now + dt.timedelta(days=settings.session_days)
        row.user.last_seen_at = now
        set_session_cookie(response, token, settings)
    return row.user


async def current_user(user: Annotated[User | None, Depends(optional_user)]) -> User:
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "not signed in")
    return user


async def admin_user(user: Annotated[User, Depends(current_user)]) -> User:
    if not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "admins only")
    return user


CurrentUser = Annotated[User, Depends(current_user)]
AdminUser = Annotated[User, Depends(admin_user)]
