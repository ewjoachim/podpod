"""Background work inside the app process. Runs once per process (hence one granian worker)."""

import datetime as dt
import logging

import anyio
import httpx
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from podpod.db import session_scope, utcnow
from podpod.feeds.refresh import refresh_feed
from podpod.models import Feed, Subscription

logger = logging.getLogger(__name__)
TICK_SECONDS = 60


async def due_feeds(maker: async_sessionmaker[AsyncSession], every: dt.timedelta) -> list[str]:
    """Feeds someone subscribes to that haven't been fetched for ``every``."""
    async with session_scope(maker) as db:
        rows = await db.scalars(
            select(Feed.id)
            .where(Feed.id.in_(select(Subscription.feed_id)))
            .where(or_(Feed.fetched_at.is_(None), Feed.fetched_at < utcnow() - every))
            .order_by(Feed.fetched_at.nulls_first())
        )
        return list(rows)


async def refresh_due_feeds(
    maker: async_sessionmaker[AsyncSession], client: httpx.AsyncClient, every: dt.timedelta
) -> int:
    feed_ids = await due_feeds(maker, every)
    for feed_id in feed_ids:
        try:
            await refresh_feed(maker, client, feed_id)
        except Exception:
            logger.exception("refreshing feed %s crashed", feed_id)
    return len(feed_ids)


async def run_forever(
    maker: async_sessionmaker[AsyncSession], client: httpx.AsyncClient, every: dt.timedelta
) -> None:
    while True:
        try:
            await refresh_due_feeds(maker, client, every)
        except Exception:
            logger.exception("feed refresh tick failed")
        await anyio.sleep(TICK_SECONDS)
