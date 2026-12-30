"""Background work inside the app process. Runs once per process (hence one granian worker)."""

import collections.abc
import datetime as dt
import logging

import anyio
import httpx
import sqlalchemy as sa
from sqlalchemy.ext import asyncio as sa_asyncio

from podpod import audio, db, models
from podpod.api import episodes
from podpod.feeds import refresh

logger = logging.getLogger(__name__)
TICK_SECONDS = 60
# How much of each person's stack is downloaded in advance.
AHEAD_S = 3 * 3600
MAX_AHEAD = 20
ACTIVE_WITHIN = dt.timedelta(days=14)


async def due_feeds(
    maker: sa_asyncio.async_sessionmaker[sa_asyncio.AsyncSession], every: dt.timedelta
) -> list[str]:
    """Feeds someone subscribes to that haven't been fetched for ``every``."""
    async with db.session_scope(maker) as session:
        rows = await session.scalars(
            sa.select(models.Feed.id)
            .where(models.Feed.id.in_(sa.select(models.Subscription.feed_id)))
            .where(sa.or_(models.Feed.fetched_at.is_(None), models.Feed.fetched_at < db.utcnow() - every))
            .order_by(models.Feed.fetched_at.nulls_first())
        )
        return list(rows)


async def refresh_due_feeds(
    maker: sa_asyncio.async_sessionmaker[sa_asyncio.AsyncSession],
    client: httpx.AsyncClient,
    every: dt.timedelta,
) -> int:
    feed_ids = await due_feeds(maker, every)
    for feed_id in feed_ids:
        try:
            await refresh.refresh_feed(maker, client, feed_id)
        except Exception:
            logger.exception("refreshing feed %s crashed", feed_id)
    return len(feed_ids)


def first_hours(
    episodes: collections.abc.Iterable[tuple[str, int | None]], seconds: int = AHEAD_S
) -> list[str]:
    """The first episodes that add up to ``seconds``, given (id, duration) pairs."""
    ids = []
    for episode_id, duration in episodes:
        ids.append(episode_id)
        seconds -= duration or 3600
        if seconds <= 0:
            break
    return ids


async def _wanted_audio(
    maker: sa_asyncio.async_sessionmaker[sa_asyncio.AsyncSession],
) -> tuple[list[str], set[str]]:
    """Episodes to fetch ahead for people who use the app, and all the ones to keep.

    Unfinished episodes are kept however long they wait: another download could have
    different ads, and the saved position would be wrong.
    """
    ahead: list[str] = []
    async with db.session_scope(maker) as session:
        users = await session.scalars(
            sa.select(models.User.id).where(models.User.last_seen_at > db.utcnow() - ACTIVE_WITHIN)
        )
        for user_id in users:
            stack = [
                episode_id for episode_id, _ in (await episodes.user_stack(session, user_id))[:MAX_AHEAD]
            ]
            rows = await session.execute(
                sa.select(models.Episode.id, models.Episode.duration_s).where(models.Episode.id.in_(stack))
            )
            durations: dict[str, int | None] = {episode_id: duration for episode_id, duration in rows}
            ahead += first_hours((episode_id, durations[episode_id]) for episode_id in stack)
        unfinished = await session.scalars(
            sa.select(models.EpisodeState.episode_id).where(
                models.EpisodeState.status.is_(None), models.EpisodeState.listened_s > 0
            )
        )
        return ahead, {*ahead, *unfinished}


async def prefetch_audio(
    maker: sa_asyncio.async_sessionmaker[sa_asyncio.AsyncSession], store: audio.AudioStore
) -> None:
    ahead, keep = await _wanted_audio(maker)
    store.evict(keep)
    await store.prefetch(ahead)


async def run_forever(tick: collections.abc.Callable[[], collections.abc.Awaitable[object]]) -> None:
    while True:
        try:
            await tick()
        except Exception:
            logger.exception("background job failed")
        await anyio.sleep(TICK_SECONDS)
