"""How long a signed-in session lasts."""

import datetime as dt

import fastapi
import pytest
import sqlalchemy as sa
from podpod import db, models

from . import conftest

pytestmark = pytest.mark.anyio


async def _session_row(app: fastapi.FastAPI, **changes: dt.datetime) -> models.AuthSession | None:
    """The only session in the database, after changing some of its fields."""
    async with db.session_scope(app.state.sessionmaker) as session:
        row = await session.scalar(sa.select(models.AuthSession))
        for name, value in changes.items():
            setattr(row, name, value)
        return row


async def test_expired_session_is_refused_and_deleted(app: fastapi.FastAPI, make_account) -> None:
    me = await make_account()
    await _session_row(app, expires_at=db.utcnow() - dt.timedelta(seconds=1))
    assert (await me.client.get("/api/me")).status_code == 401
    assert await _session_row(app) is None


async def test_session_is_extended_when_used(app: fastapi.FastAPI, make_account) -> None:
    me = await make_account()
    soon = db.utcnow() + conftest.days(1)
    await _session_row(app, last_used_at=db.utcnow() - conftest.days(2), expires_at=soon)
    response = await me.client.get("/api/me")
    assert response.status_code == 200 and "set-cookie" in response.headers
    row = await _session_row(app)
    assert row is not None and row.expires_at > soon + conftest.days(1)


async def test_session_is_extended_at_most_once_a_day(app: fastapi.FastAPI, make_account) -> None:
    me = await make_account()
    soon = db.utcnow() + conftest.days(1)
    await _session_row(app, last_used_at=db.utcnow() - dt.timedelta(hours=23), expires_at=soon)
    assert "set-cookie" not in (await me.client.get("/api/me")).headers
    row = await _session_row(app)
    assert row is not None and row.expires_at == soon


async def test_disabled_user_is_refused_even_with_a_session(app: fastapi.FastAPI, make_account) -> None:
    me = await make_account()
    async with db.session_scope(app.state.sessionmaker) as session:
        (await session.get_one(models.User, me.user.id)).disabled_at = db.utcnow()
    assert (await me.client.get("/api/me")).status_code == 401
