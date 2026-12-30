"""Alembic environment: async engine, same connection setup as the app (WAL, BEGIN IMMEDIATE)."""

import asyncio

import sqlalchemy as sa
from alembic import context
from podpod import db, models

config = context.config
target_metadata = models.Base.metadata


def _run(connection: sa.Connection) -> None:
    # render_as_batch: SQLite can't ALTER most things; batch mode rebuilds the table instead.
    context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


async def _run_async() -> None:
    engine = db.make_engine(config.attributes["database_path"])
    async with engine.connect() as connection:
        await connection.run_sync(_run)
        await connection.commit()
    await engine.dispose()


asyncio.run(_run_async())
