"""Turning fetched feeds into catalog rows.

Network and parsing happen *outside* any transaction: every transaction takes SQLite's write
lock up front (BEGIN IMMEDIATE), so holding one across a 20-second fetch would stall every
other writer. Each step is: short read → slow work with no lock → short write.
"""

import dataclasses
import logging
import re
import urllib.parse

import anyio
import httpx
import sqlalchemy as sa
from sqlalchemy.ext import asyncio as sa_asyncio

from podpod import db, models
from podpod.feeds import discover, fetch, groups, parse

logger = logging.getLogger(__name__)
_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:(?!\d)")
_NOT_A_URL = "That doesn't look like a feed URL."


class FeedError(Exception):
    """A feed couldn't be fetched or parsed. The message is safe to show to the user."""


class NotAFeedError(FeedError):
    """The URL leads to something else, such as a web page. ``feed_url`` is the feed it announces."""

    def __init__(self, message: str, feed_url: str | None) -> None:
        super().__init__(message)
        self.feed_url = feed_url


def normalize_feed_url(raw: str) -> str:
    url = raw.strip()
    if url.startswith(("feed://", "pcast://", "itpc://", "podcast://")):
        url = "https://" + url.split("://", 1)[1]
    if "://" not in url:
        if _SCHEME.match(url):  # "javascript:…", "mailto:…": a scheme, but not one we fetch
            raise FeedError(_NOT_A_URL)
        url = "https://" + url
    try:
        parts = urllib.parse.urlsplit(url)
        parts.port  # ruff: ignore[useless-expression]  # raises on a malformed port
    except ValueError as exc:
        raise FeedError(_NOT_A_URL) from exc
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise FeedError(_NOT_A_URL)
    return url


async def _fetch_and_parse(
    client: httpx.AsyncClient, url: str, etag: str | None, last_modified: str | None
) -> tuple[fetch.Fetched, parse.ParsedFeed] | fetch.NotModified:
    try:
        fetched = await fetch.fetch_feed(client, url, etag=etag, last_modified=last_modified)
    except fetch.FeedFetchError as exc:
        msg = f"Couldn't fetch the feed: {exc}"
        raise FeedError(msg) from exc
    if isinstance(fetched, fetch.NotModified):
        return fetched
    try:
        parsed = await anyio.to_thread.run_sync(parse.parse_feed, fetched.body)
    except parse.FeedParseError as exc:
        msg = f"That URL isn't a podcast feed: {exc}"
        feed_url = await anyio.to_thread.run_sync(discover.find_feed, fetched.body, url)
        raise NotAFeedError(msg, feed_url) from exc
    return fetched, parsed


async def _apply(
    session: sa_asyncio.AsyncSession, feed: models.Feed, fetched: fetch.Fetched, parsed: parse.ParsedFeed
) -> None:
    now = db.utcnow()
    feed.fetched_at = feed.last_success_at = now
    feed.last_error = None
    feed.etag, feed.last_modified = fetched.etag, fetched.last_modified
    feed.title = parsed.title or feed.title
    feed.author, feed.artwork_url = parsed.author, parsed.artwork_url
    feed.link, feed.description = parsed.link, parsed.description
    feed.categories = parsed.categories
    if fetched.moved_to and fetched.moved_to != feed.url:
        taken = await session.scalar(sa.select(models.Feed.id).where(models.Feed.url == fetched.moved_to))
        if taken is None:
            logger.info("feed %s moved: %s -> %s", feed.id, feed.url, fetched.moved_to)
            feed.url = fetched.moved_to

    existing = {
        e.guid_hash: e
        for e in await session.scalars(sa.select(models.Episode).where(models.Episode.feed_id == feed.id))
    }
    present = set()
    for item in parsed.episodes:
        present.add(item.guid_hash)
        values = dataclasses.asdict(item)
        episode = existing.get(item.guid_hash)
        if episode is None:
            values["pub_date"] = item.pub_date or now
            session.add(models.Episode(feed_id=feed.id, first_seen_at=now, **values))
            continue
        if item.pub_date is None:
            values.pop("pub_date")  # keep the date we inferred the first time
        for key, value in values.items():
            setattr(episode, key, value)
        episode.gone_from_feed_at = None
    await session.flush()
    episodes = list(await session.scalars(sa.select(models.Episode).where(models.Episode.feed_id == feed.id)))
    found = groups.find_groups((e.id, e.title, e.pub_date) for e in episodes)
    for episode in episodes:
        group = found.get(episode.id)
        episode.group_key = group.key if group else None
        episode.part_index = group.index if group else None
        episode.part_total = group.total if group else None
    for guid_hash, episode in existing.items():
        if guid_hash not in present and episode.gone_from_feed_at is None:
            episode.gone_from_feed_at = now


@dataclasses.dataclass(frozen=True)
class OpenedFeed:
    url: str
    fetched: fetch.Fetched
    parsed: parse.ParsedFeed

    @property
    def urls(self) -> set[str]:
        """Where it was found, and where it moved to."""
        return {self.url, self.fetched.moved_to or self.url}


async def open_feed(client: httpx.AsyncClient, url: str) -> OpenedFeed:
    """Read the feed at ``url``, or the one announced by the page there. Nothing is stored."""
    try:
        result = await _fetch_and_parse(client, url, None, None)
    except NotAFeedError as exc:
        if exc.feed_url is None:
            raise
        url = normalize_feed_url(exc.feed_url)
        result = await _fetch_and_parse(client, url, None, None)
    assert not isinstance(result, fetch.NotModified)  # ruff: ignore[assert]  # no validators were sent
    return OpenedFeed(url, *result)


async def add_feed(
    maker: sa_asyncio.async_sessionmaker[sa_asyncio.AsyncSession], client: httpx.AsyncClient, url: str
) -> str:
    """Return the id of the feed that ``open_feed`` finds at ``url``, storing it if it's new."""
    url = normalize_feed_url(url)
    async with db.session_scope(maker) as session:
        feed_id = await session.scalar(sa.select(models.Feed.id).where(models.Feed.url == url))
    if feed_id is not None:
        return feed_id

    opened = await open_feed(client, url)
    async with db.session_scope(maker) as session:
        # Someone may have added it meanwhile, or it may be known under its new URL.
        feed = await session.scalar(sa.select(models.Feed).where(models.Feed.url.in_(opened.urls)))
        if feed is None:
            feed = models.Feed(url=opened.fetched.moved_to or opened.url)
            session.add(feed)
            await session.flush()
        await _apply(session, feed, opened.fetched, opened.parsed)
        return feed.id


async def refresh_feed(
    maker: sa_asyncio.async_sessionmaker[sa_asyncio.AsyncSession], client: httpx.AsyncClient, feed_id: str
) -> None:
    async with db.session_scope(maker) as session:
        feed = await session.get_one(models.Feed, feed_id)
        url, etag, last_modified = feed.url, feed.etag, feed.last_modified
    try:
        result = await _fetch_and_parse(client, url, etag, last_modified)
    except FeedError as exc:
        async with db.session_scope(maker) as session:
            feed = await session.get_one(models.Feed, feed_id)
            feed.fetched_at, feed.last_error = db.utcnow(), str(exc)
        logger.info("refresh of %s failed: %s", url, exc)
        return
    async with db.session_scope(maker) as session:
        feed = await session.get_one(models.Feed, feed_id)
        if isinstance(result, fetch.NotModified):
            feed.fetched_at = feed.last_success_at = db.utcnow()
            feed.last_error = None
            return
        await _apply(session, feed, *result)
