"""Turning fetched feeds into catalog rows.

Network and parsing happen *outside* any transaction: every transaction takes SQLite's write
lock up front (BEGIN IMMEDIATE), so holding one across a 20-second fetch would stall every
other writer. Each step is: short read → slow work with no lock → short write.
"""

import dataclasses
import logging
import re
from urllib.parse import urlsplit

import anyio
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from podpod.db import session_scope, utcnow
from podpod.feeds.fetch import FeedFetchError, Fetched, NotModified, fetch_feed
from podpod.feeds.groups import find_groups
from podpod.feeds.parse import FeedParseError, ParsedFeed, parse_feed
from podpod.models import Episode, Feed

logger = logging.getLogger(__name__)
_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:(?!\d)")
_NOT_A_URL = "That doesn't look like a feed URL."


class FeedError(Exception):
    """A feed couldn't be fetched or parsed. The message is safe to show to the user."""


def normalize_feed_url(raw: str) -> str:
    url = raw.strip()
    if url.startswith(("feed://", "pcast://", "itpc://", "podcast://")):
        url = "https://" + url.split("://", 1)[1]
    if "://" not in url:
        if _SCHEME.match(url):  # "javascript:…", "mailto:…": a scheme, but not one we fetch
            raise FeedError(_NOT_A_URL)
        url = "https://" + url
    try:
        parts = urlsplit(url)
        parts.port  # ruff: ignore[useless-expression]  # raises on a malformed port
    except ValueError as exc:
        raise FeedError(_NOT_A_URL) from exc
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise FeedError(_NOT_A_URL)
    return url


async def _fetch_and_parse(
    client: httpx.AsyncClient, url: str, etag: str | None, last_modified: str | None
) -> tuple[Fetched, ParsedFeed] | NotModified:
    try:
        fetched = await fetch_feed(client, url, etag=etag, last_modified=last_modified)
    except FeedFetchError as exc:
        msg = f"Couldn't fetch the feed: {exc}"
        raise FeedError(msg) from exc
    if isinstance(fetched, NotModified):
        return fetched
    try:
        parsed = await anyio.to_thread.run_sync(parse_feed, fetched.body)
    except FeedParseError as exc:
        msg = f"That URL isn't a podcast feed: {exc}"
        raise FeedError(msg) from exc
    return fetched, parsed


async def _apply(db: AsyncSession, feed: Feed, fetched: Fetched, parsed: ParsedFeed) -> None:
    now = utcnow()
    feed.fetched_at = feed.last_success_at = now
    feed.last_error = None
    feed.etag, feed.last_modified = fetched.etag, fetched.last_modified
    feed.title = parsed.title or feed.title
    feed.author, feed.artwork_url = parsed.author, parsed.artwork_url
    feed.link, feed.description = parsed.link, parsed.description
    if fetched.moved_to and fetched.moved_to != feed.url:
        taken = await db.scalar(select(Feed.id).where(Feed.url == fetched.moved_to))
        if taken is None:
            logger.info("feed %s moved: %s -> %s", feed.id, feed.url, fetched.moved_to)
            feed.url = fetched.moved_to

    existing = {e.guid_hash: e for e in await db.scalars(select(Episode).where(Episode.feed_id == feed.id))}
    present = set()
    for item in parsed.episodes:
        present.add(item.guid_hash)
        values = dataclasses.asdict(item)
        episode = existing.get(item.guid_hash)
        if episode is None:
            values["pub_date"] = item.pub_date or now
            db.add(Episode(feed_id=feed.id, first_seen_at=now, **values))
            continue
        if item.pub_date is None:
            values.pop("pub_date")  # keep the date we inferred the first time
        for key, value in values.items():
            setattr(episode, key, value)
        episode.gone_from_feed_at = None
    await db.flush()
    episodes = list(await db.scalars(select(Episode).where(Episode.feed_id == feed.id)))
    groups = find_groups((e.id, e.title, e.pub_date) for e in episodes)
    for episode in episodes:
        group = groups.get(episode.id)
        episode.group_key = group.key if group else None
        episode.part_index = group.index if group else None
        episode.part_total = group.total if group else None
    for guid_hash, episode in existing.items():
        if guid_hash not in present and episode.gone_from_feed_at is None:
            episode.gone_from_feed_at = now


async def add_feed(maker: async_sessionmaker[AsyncSession], client: httpx.AsyncClient, url: str) -> str:
    """Return the id of the feed at ``url``, fetching and storing it if it's new."""
    url = normalize_feed_url(url)
    async with session_scope(maker) as db:
        feed_id = await db.scalar(select(Feed.id).where(Feed.url == url))
    if feed_id is not None:
        return feed_id

    result = await _fetch_and_parse(client, url, None, None)
    assert not isinstance(result, NotModified)  # ruff: ignore[assert]  # no validators were sent
    fetched, parsed = result
    final_url = fetched.moved_to or url
    async with session_scope(maker) as db:
        # Someone may have added it meanwhile, or it may be known under its new URL.
        feed = await db.scalar(select(Feed).where(Feed.url.in_({url, final_url})))
        if feed is None:
            feed = Feed(url=final_url)
            db.add(feed)
            await db.flush()
        await _apply(db, feed, fetched, parsed)
        return feed.id


async def refresh_feed(
    maker: async_sessionmaker[AsyncSession], client: httpx.AsyncClient, feed_id: str
) -> None:
    async with session_scope(maker) as db:
        feed = await db.get_one(Feed, feed_id)
        url, etag, last_modified = feed.url, feed.etag, feed.last_modified
    try:
        result = await _fetch_and_parse(client, url, etag, last_modified)
    except FeedError as exc:
        async with session_scope(maker) as db:
            feed = await db.get_one(Feed, feed_id)
            feed.fetched_at, feed.last_error = utcnow(), str(exc)
        logger.info("refresh of %s failed: %s", url, exc)
        return
    async with session_scope(maker) as db:
        feed = await db.get_one(Feed, feed_id)
        if isinstance(result, NotModified):
            feed.fetched_at = feed.last_success_at = utcnow()
            feed.last_error = None
            return
        await _apply(db, feed, *result)
