"""Background work inside the app process. Runs once per process (hence one granian worker)."""

import datetime as dt
import logging
from collections.abc import Awaitable, Callable

import anyio
import httpx
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from podpod.api.episodes import user_stack
from podpod.audio import AudioStore
from podpod.db import session_scope, utcnow
from podpod.feeds.refresh import refresh_feed
from podpod.models import Episode, EpisodeState, Feed, Subscription, User

logger = logging.getLogger(__name__)
TICK_SECONDS = 60
# How much of each person's stack is downloaded in advance.
AHEAD_S = 3 * 3600
MAX_AHEAD = 20
ACTIVE_WITHIN = dt.timedelta(days=14)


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


async def _wanted_audio(maker: async_sessionmaker[AsyncSession]) -> tuple[list[str], set[str]]:
    """Episodes to fetch ahead for people who use the app, and all the ones to keep.

    Unfinished episodes are kept however long they wait: another download could have
    different ads, and the saved position would be wrong.
    """
    ahead: list[str] = []
    async with session_scope(maker) as db:
        users = await db.scalars(select(User.id).where(User.last_seen_at > utcnow() - ACTIVE_WITHIN))
        for user_id in users:
            stack = [episode_id for episode_id, _ in (await user_stack(db, user_id))[:MAX_AHEAD]]
            rows = await db.execute(select(Episode.id, Episode.duration_s).where(Episode.id.in_(stack)))
            durations: dict[str, int | None] = {episode_id: duration for episode_id, duration in rows}
            budget = AHEAD_S
            for episode_id in stack:
                ahead.append(episode_id)
                budget -= durations[episode_id] or 3600
                if budget <= 0:
                    break
        unfinished = await db.scalars(
            select(EpisodeState.episode_id).where(EpisodeState.status.is_(None), EpisodeState.listened_s > 0)
        )
        return ahead, {*ahead, *unfinished}


async def prefetch_audio(maker: async_sessionmaker[AsyncSession], store: AudioStore) -> None:
    ahead, keep = await _wanted_audio(maker)
    store.evict(keep)
    await store.prefetch(ahead)


async def run_forever(tick: Callable[[], Awaitable[object]]) -> None:
    while True:
        try:
            await tick()
        except Exception:
            logger.exception("background job failed")
        await anyio.sleep(TICK_SECONDS)
