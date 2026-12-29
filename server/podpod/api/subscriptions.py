"""Subscriptions: add a feed, list, reorder, change settings, list a feed's episodes."""

import datetime as dt
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from podpod.api.episodes import EpisodeStatus, episode_status
from podpod.auth.sessions import CurrentUser
from podpod.db import session_scope, utcnow
from podpod.deps import DB
from podpod.feeds.refresh import FeedError, add_feed, refresh_feed
from podpod.models import Episode, EpisodeState, Subscription, User
from podpod.ranking import key_between
from podpod.stack import Side, side_of

router = APIRouter(prefix="/api/subscriptions", tags=["subscriptions"])


class FeedOut(BaseModel):
    id: str
    url: str
    title: str | None
    author: str | None
    artwork_url: str | None
    link: str | None
    last_success_at: dt.datetime | None
    last_error: str | None


class SubscriptionOut(BaseModel):
    id: str
    feed: FeedOut
    rank: str
    pivot_at: dt.datetime | None
    oldest_at: dt.datetime | None
    trim_start_s: int
    trim_end_s: int
    speed: float | None
    paused: bool
    subscribed_at: dt.datetime
    episode_count: int


class SubscriptionCreate(BaseModel):
    url: Annotated[str, Field(min_length=3, max_length=2000)]
    # Where the pivot goes: at the time of subscribing, or before the first episode.
    start: Literal["now", "beginning"] = "now"


class SubscriptionPatch(BaseModel):
    """Only the fields that are sent change. Null is a value for the dates and the speed."""

    paused: bool | None = None
    pivot_at: AwareDatetime | None = None
    oldest_at: AwareDatetime | None = None
    trim_start_s: Annotated[int | None, Field(ge=0, le=600)] = None
    trim_end_s: Annotated[int | None, Field(ge=0, le=600)] = None
    speed: Annotated[float | None, Field(ge=0.5, le=3)] = None


class Move(BaseModel):
    after_id: str | None  # None = move to the top


class EpisodeOut(BaseModel):
    id: str
    title: str
    pub_date: dt.datetime
    duration_s: int | None
    is_video: bool
    episode_type: str | None
    itunes_season: int | None
    itunes_episode: int | None
    link: str | None
    gone_from_feed: bool
    side: Side
    status: EpisodeStatus
    position_s: float
    listened_s: float
    last_played_at: dt.datetime | None


async def _out(db: DB, subs: list[Subscription]) -> list[SubscriptionOut]:
    rows = await db.execute(
        select(Episode.feed_id, func.count())
        .where(Episode.feed_id.in_({s.feed_id for s in subs}))
        .group_by(Episode.feed_id)
    )
    counts: dict[str, int] = {feed_id: n for feed_id, n in rows}
    return [
        SubscriptionOut(
            id=s.id,
            feed=FeedOut.model_validate(s.feed, from_attributes=True),
            rank=s.rank,
            pivot_at=s.pivot_at,
            oldest_at=s.oldest_at,
            trim_start_s=s.trim_start_s,
            trim_end_s=s.trim_end_s,
            speed=s.speed,
            paused=s.paused,
            subscribed_at=s.subscribed_at,
            episode_count=counts.get(s.feed_id, 0),
        )
        for s in subs
    ]


async def _get(db: DB, user: User, subscription_id: str) -> Subscription:
    sub = await db.scalar(
        select(Subscription)
        .options(joinedload(Subscription.feed))
        .where(Subscription.id == subscription_id, Subscription.user_id == user.id)
    )
    if sub is None:  # someone else's subscription looks exactly like a missing one
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such subscription")
    return sub


@router.get("")
async def list_subscriptions(user: CurrentUser, db: DB) -> list[SubscriptionOut]:
    subs = list(
        await db.scalars(
            select(Subscription)
            .options(joinedload(Subscription.feed))
            .where(Subscription.user_id == user.id)
            .order_by(Subscription.rank)
        )
    )
    return await _out(db, subs)


@router.post("", status_code=status.HTTP_201_CREATED)
async def subscribe(body: SubscriptionCreate, user: CurrentUser, request: Request) -> SubscriptionOut:
    # No request-scoped transaction here: fetching a new feed can take seconds, and a
    # transaction holds SQLite's write lock (see podpod.feeds.refresh).
    maker = request.app.state.sessionmaker
    try:
        feed_id = await add_feed(maker, request.app.state.http, body.url)
    except FeedError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    async with session_scope(maker) as db:
        if await db.scalar(
            select(Subscription.id).where(Subscription.user_id == user.id, Subscription.feed_id == feed_id)
        ):
            raise HTTPException(status.HTTP_409_CONFLICT, "you're already subscribed to this podcast")
        last = await db.scalar(select(func.max(Subscription.rank)).where(Subscription.user_id == user.id))
        sub = Subscription(
            user_id=user.id,
            feed_id=feed_id,
            rank=key_between(last, None),
            pivot_at=utcnow() if body.start == "now" else None,
        )
        db.add(sub)
        await db.flush()
        return (await _out(db, [await _get(db, user, sub.id)]))[0]


@router.patch("/{subscription_id}")
async def update_subscription(
    subscription_id: str, patch: SubscriptionPatch, user: CurrentUser, db: DB
) -> SubscriptionOut:
    sub = await _get(db, user, subscription_id)
    if patch.paused is not None:
        sub.paused = patch.paused
    if "pivot_at" in patch.model_fields_set:
        sub.pivot_at = patch.pivot_at
    if "oldest_at" in patch.model_fields_set:
        sub.oldest_at = patch.oldest_at
    if "speed" in patch.model_fields_set:
        sub.speed = patch.speed
    if patch.trim_start_s is not None:
        sub.trim_start_s = patch.trim_start_s
    if patch.trim_end_s is not None:
        sub.trim_end_s = patch.trim_end_s
    await db.flush()
    return (await _out(db, [sub]))[0]


@router.post("/{subscription_id}/move")
async def move_subscription(subscription_id: str, body: Move, user: CurrentUser, db: DB) -> SubscriptionOut:
    """Place a subscription right after another one (or first). Writes only this row."""
    sub = await _get(db, user, subscription_id)
    ranks = select(Subscription.rank).where(Subscription.user_id == user.id, Subscription.id != sub.id)
    if body.after_id is None:
        before = None
        after = await db.scalar(ranks.order_by(Subscription.rank).limit(1))
    else:
        before = (await _get(db, user, body.after_id)).rank
        after = await db.scalar(ranks.where(Subscription.rank > before).order_by(Subscription.rank).limit(1))
    sub.rank = key_between(before, after)
    await db.flush()
    return (await _out(db, [sub]))[0]


@router.delete("/{subscription_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unsubscribe(subscription_id: str, user: CurrentUser, db: DB) -> None:
    await db.delete(await _get(db, user, subscription_id))


@router.post("/{subscription_id}/refresh")
async def refresh_subscription(subscription_id: str, user: CurrentUser, request: Request) -> SubscriptionOut:
    maker = request.app.state.sessionmaker
    async with session_scope(maker) as db:
        feed_id = (await _get(db, user, subscription_id)).feed_id
    await refresh_feed(maker, request.app.state.http, feed_id)
    async with session_scope(maker) as db:
        return (await _out(db, [await _get(db, user, subscription_id)]))[0]


@router.get("/{subscription_id}/episodes")
async def list_episodes(subscription_id: str, user: CurrentUser, db: DB) -> list[EpisodeOut]:
    """In listening order: from the pivot on, oldest first; then before it, newest first."""
    sub = await _get(db, user, subscription_id)
    # The feed lists newest first, so a higher feed_index means older at equal dates.
    oldest_first = list(
        await db.scalars(
            select(Episode)
            .where(Episode.feed_id == sub.feed_id)
            .order_by(Episode.pub_date, Episode.itunes_episode, Episode.part_index, Episode.feed_index.desc())
        )
    )
    states = {
        s.episode_id: s
        for s in await db.scalars(
            select(EpisodeState)
            .join(Episode, Episode.id == EpisodeState.episode_id)
            .where(EpisodeState.user_id == user.id, Episode.feed_id == sub.feed_id)
        )
    }
    sides = {e.id: side_of(e.pub_date, sub.pivot_at, sub.oldest_at) for e in oldest_first}
    new = [e for e in oldest_first if sides[e.id] == "new"]
    before = [e for e in reversed(oldest_first) if sides[e.id] != "new"]
    return [
        EpisodeOut(
            id=e.id,
            title=e.title,
            pub_date=e.pub_date,
            duration_s=e.duration_s,
            is_video=e.is_video,
            episode_type=e.episode_type,
            itunes_season=e.itunes_season,
            itunes_episode=e.itunes_episode,
            link=e.link,
            gone_from_feed=e.gone_from_feed_at is not None,
            side=sides[e.id],
            status=episode_status(states.get(e.id)),
            position_s=states[e.id].position_s if e.id in states else 0,
            listened_s=states[e.id].listened_s if e.id in states else 0,
            last_played_at=states[e.id].last_played_at if e.id in states else None,
        )
        for e in new + before
    ]
