"""Async SQLite access.

SQLite has no async API: aiosqlite runs each connection in a background thread. The point of
going async is that database waits (up to ``busy_timeout``) never block the event loop that
also runs the job worker.

Every transaction starts with ``BEGIN IMMEDIATE``: the write lock is taken up front, so a
read-modify-write can't lose an update to a concurrent writer. Reads pay
for it by serialising with writers, which is fine at this scale.
"""

import contextlib
import datetime as dt
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

import anyio
from sqlalchemy import String, TypeDecorator, event
from sqlalchemy.engine import Dialect
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def make_engine(path: Path | str) -> AsyncEngine:
    url = "sqlite+aiosqlite:///:memory:" if str(path) == ":memory:" else f"sqlite+aiosqlite:///{path}"
    engine = create_async_engine(url)

    @event.listens_for(engine.sync_engine, "connect")
    def _on_connect(dbapi_connection: Any, _record: Any) -> None:
        # Let SQLAlchemy (not the driver) emit BEGIN, so we can make it IMMEDIATE.
        dbapi_connection.isolation_level = None
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    @event.listens_for(engine.sync_engine, "begin")
    def _on_begin(conn: Any) -> None:
        conn.exec_driver_sql("BEGIN IMMEDIATE")

    return engine


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


@contextlib.asynccontextmanager
async def session_scope(
    maker: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[AsyncSession]:
    """One transaction per request: commit on success, roll back on error.

    Shielded from cancellation: cancelling aiosqlite in the middle of a call leaves a task that
    never ends, and the process can't exit. It's one more reason to keep transactions short.
    """
    with anyio.CancelScope(shield=True):
        async with maker() as session, session.begin():
            yield session


class UTCDateTime(TypeDecorator[dt.datetime]):
    """Timezone-aware UTC datetimes stored as ISO 8601 text (sortable, readable in sqlite3)."""

    impl = String(32)
    cache_ok = True

    def process_bind_param(self, value: dt.datetime | None, dialect: Dialect) -> str | None:
        if value is None:
            return None
        if value.tzinfo is None:
            msg = "naive datetime; use podpod.db.utcnow()"
            raise ValueError(msg)
        return value.astimezone(dt.UTC).isoformat(timespec="microseconds")

    def process_result_value(self, value: str | None, dialect: Dialect) -> dt.datetime | None:
        return None if value is None else dt.datetime.fromisoformat(value)


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)
