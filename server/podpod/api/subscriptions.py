"""Subscriptions: add a feed, list, reorder, change settings, list a feed's episodes."""

import collections
import datetime as dt
from typing import Annotated, Literal

import fastapi
import pydantic
import sqlalchemy as sa
from sqlalchemy import orm

from podpod import db, deps, filtering, models, ranking, stack
from podpod.api import episodes
from podpod.auth import sessions
from podpod.feeds import refresh

router = fastapi.APIRouter(prefix="/api/subscriptions", tags=["subscriptions"])


class FeedOut(pydantic.BaseModel):
    id: str
    url: str
    title: str | None
    author: str | None
    artwork_url: str | None
    link: str | None
    last_success_at: dt.datetime | None
    last_error: str | None


class SubscriptionOut(pydantic.BaseModel):
    id: str
    feed: FeedOut
    rank: str
    pivot_at: dt.datetime | None
    trim_start_s: int
    trim_end_s: int
    speed: float | None
    paused: bool
    filters: filtering.Filters
    subscribed_at: dt.datetime
    episode_count: int
    played_count: int
    unplayed_count: int  # neither videos nor what the filters leave out
    new_count: int  # the unplayed ones it follows


class SubscriptionCreate(pydantic.BaseModel):
    url: Annotated[str, pydantic.Field(min_length=3, max_length=2000)]
    # Where the pivot goes: at the time of subscribing, or before the first episode.
    start: Literal["now", "beginning"] = "now"


class SubscriptionPatch(pydantic.BaseModel):
    """Only the fields that are sent change. Null is a value for the pivot and the speed."""

    paused: bool | None = None
    pivot_at: pydantic.AwareDatetime | None = None
    trim_start_s: Annotated[int | None, pydantic.Field(ge=0, le=600)] = None
    trim_end_s: Annotated[int | None, pydantic.Field(ge=0, le=600)] = None
    speed: Annotated[float | None, pydantic.Field(ge=0.5, le=3)] = None
    filters: filtering.Filters | None = None  # replaces all of them


class Move(pydantic.BaseModel):
    after_id: str | None  # None = move to the top


class EpisodeOut(pydantic.BaseModel):
    id: str
    title: str
    pub_date: dt.datetime
    duration_s: int | None
    is_video: bool
    episode_type: str | None
    itunes_season: int | None
    itunes_episode: int | None
    link: str | None
    image_url: str | None
    gone_from_feed: bool
    part_index: int | None
    part_total: int | None
    side: stack.Side
    left_out: bool
    status: episodes.EpisodeStatus
    position_s: float
    listened_s: float
    last_played_at: dt.datetime | None


async def _out(session: deps.DB, subs: list[models.Subscription]) -> list[SubscriptionOut]:
    pivots = {s.id: s.pivot_at for s in subs}
    rules = {s.id: filtering.Filters.model_validate_json(s.filters_json) for s in subs}
    rows = await session.execute(
        sa.select(
            models.Subscription.id,
            models.Episode.title,
            models.Episode.duration_s,
            models.Episode.pub_date,
            models.Episode.group_key,
            models.Episode.is_video,
            models.EpisodeState.status,
        )
        .join(models.Episode, models.Episode.feed_id == models.Subscription.feed_id)
        .outerjoin(
            models.EpisodeState,
            sa.and_(
                models.EpisodeState.episode_id == models.Episode.id,
                models.EpisodeState.user_id == models.Subscription.user_id,
            ),
        )
        .where(models.Subscription.id.in_(pivots))
    )
    rows = list(rows)
    new = [r for r in rows if stack.side_of(r.pub_date, pivots[r.id]) == "new"]
    new_series = {(r.id, r.group_key) for r in new if r.group_key}
    unplayed = [
        r
        for r in rows
        if r.status is None and not r.is_video and not rules[r.id].leave_out(r.title, r.duration_s)
    ]
    episode_counts = collections.Counter(r.id for r in rows)
    played_counts = collections.Counter(r.id for r in rows if r.status)
    unplayed_counts = collections.Counter(r.id for r in unplayed)
    new_counts = collections.Counter(
        r.id
        for r in unplayed
        if (r.id, r.group_key) in new_series or stack.side_of(r.pub_date, pivots[r.id]) == "new"
    )
    return [
        SubscriptionOut(
            id=s.id,
            feed=FeedOut.model_validate(s.feed, from_attributes=True),
            rank=s.rank,
            pivot_at=s.pivot_at,
            trim_start_s=s.trim_start_s,
            trim_end_s=s.trim_end_s,
            speed=s.speed,
            paused=s.paused,
            filters=rules[s.id],
            subscribed_at=s.subscribed_at,
            episode_count=episode_counts[s.id],
            played_count=played_counts[s.id],
            unplayed_count=unplayed_counts[s.id],
            new_count=new_counts[s.id],
        )
        for s in subs
    ]


async def _get(session: deps.DB, user: models.User, subscription_id: str) -> models.Subscription:
    sub = await session.scalar(
        sa.select(models.Subscription)
        .options(orm.joinedload(models.Subscription.feed))
        .where(models.Subscription.id == subscription_id, models.Subscription.user_id == user.id)
    )
    if sub is None:  # someone else's subscription looks exactly like a missing one
        raise fastapi.HTTPException(fastapi.status.HTTP_404_NOT_FOUND, "no such subscription")
    return sub


@router.get("")
async def list_subscriptions(user: sessions.CurrentUser, session: deps.DB) -> list[SubscriptionOut]:
    subs = list(
        await session.scalars(
            sa.select(models.Subscription)
            .options(orm.joinedload(models.Subscription.feed))
            .where(models.Subscription.user_id == user.id)
            .order_by(models.Subscription.rank)
        )
    )
    return await _out(session, subs)


@router.post("", status_code=fastapi.status.HTTP_201_CREATED)
async def subscribe(
    body: SubscriptionCreate, user: sessions.CurrentUser, request: fastapi.Request
) -> SubscriptionOut:
    # No request-scoped transaction here: fetching a new feed can take seconds, and a
    # transaction holds SQLite's write lock (see podpod.feeds.refresh).
    maker = request.app.state.sessionmaker
    try:
        feed_id = await refresh.add_feed(maker, request.app.state.http, body.url)
    except refresh.FeedError as exc:
        raise fastapi.HTTPException(fastapi.status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    async with db.session_scope(maker) as session:
        if await session.scalar(
            sa.select(models.Subscription.id).where(
                models.Subscription.user_id == user.id, models.Subscription.feed_id == feed_id
            )
        ):
            raise fastapi.HTTPException(
                fastapi.status.HTTP_409_CONFLICT, "You're already subscribed to this podcast"
            )
        last = await session.scalar(
            sa.select(sa.func.max(models.Subscription.rank)).where(models.Subscription.user_id == user.id)
        )
        sub = models.Subscription(
            user_id=user.id,
            feed_id=feed_id,
            rank=ranking.key_between(last, None),
            pivot_at=db.utcnow() if body.start == "now" else None,
        )
        session.add(sub)
        await session.flush()
        return (await _out(session, [await _get(session, user, sub.id)]))[0]


@router.patch("/{subscription_id}")
async def update_subscription(
    subscription_id: str, patch: SubscriptionPatch, user: sessions.CurrentUser, session: deps.DB
) -> SubscriptionOut:
    sub = await _get(session, user, subscription_id)
    if patch.paused is not None:
        sub.paused = patch.paused
    if "pivot_at" in patch.model_fields_set:
        sub.pivot_at = patch.pivot_at
    if "speed" in patch.model_fields_set:
        sub.speed = patch.speed
    if patch.trim_start_s is not None:
        sub.trim_start_s = patch.trim_start_s
    if patch.trim_end_s is not None:
        sub.trim_end_s = patch.trim_end_s
    if patch.filters is not None:
        sub.filters_json = patch.filters.model_dump_json()
    await session.flush()
    return (await _out(session, [sub]))[0]


@router.post("/{subscription_id}/move")
async def move_subscription(
    subscription_id: str, body: Move, user: sessions.CurrentUser, session: deps.DB
) -> SubscriptionOut:
    """Place a subscription right after another one (or first). Writes only this row."""
    sub = await _get(session, user, subscription_id)
    ranks = sa.select(models.Subscription.rank).where(
        models.Subscription.user_id == user.id, models.Subscription.id != sub.id
    )
    if body.after_id is None:
        before = None
        after = await session.scalar(ranks.order_by(models.Subscription.rank).limit(1))
    else:
        before = (await _get(session, user, body.after_id)).rank
        after = await session.scalar(
            ranks.where(models.Subscription.rank > before).order_by(models.Subscription.rank).limit(1)
        )
    sub.rank = ranking.key_between(before, after)
    await session.flush()
    return (await _out(session, [sub]))[0]


@router.delete("/{subscription_id}", status_code=fastapi.status.HTTP_204_NO_CONTENT)
async def unsubscribe(subscription_id: str, user: sessions.CurrentUser, session: deps.DB) -> None:
    await session.delete(await _get(session, user, subscription_id))


@router.post("/{subscription_id}/refresh")
async def refresh_subscription(
    subscription_id: str, user: sessions.CurrentUser, request: fastapi.Request
) -> SubscriptionOut:
    maker = request.app.state.sessionmaker
    async with db.session_scope(maker) as session:
        feed_id = (await _get(session, user, subscription_id)).feed_id
    await refresh.refresh_feed(maker, request.app.state.http, feed_id)
    async with db.session_scope(maker) as session:
        return (await _out(session, [await _get(session, user, subscription_id)]))[0]


@router.get("/{subscription_id}/episodes")
async def list_episodes(
    subscription_id: str, user: sessions.CurrentUser, session: deps.DB
) -> list[EpisodeOut]:
    """In listening order: from the pivot on, oldest first; then before it, newest first.

    The parts of a series stay together, in order."""
    sub = await _get(session, user, subscription_id)
    found = {
        e.id: e
        for e in await session.scalars(sa.select(models.Episode).where(models.Episode.feed_id == sub.feed_id))
    }
    states = {
        s.episode_id: s
        for s in await session.scalars(
            sa.select(models.EpisodeState)
            .join(models.Episode, models.Episode.id == models.EpisodeState.episode_id)
            .where(models.EpisodeState.user_id == user.id, models.Episode.feed_id == sub.feed_id)
        )
    }
    order = stack.show_order(
        (
            stack.StackEpisode(
                id=e.id,
                show_id=e.feed_id,
                pub_date=e.pub_date,
                feed_index=e.feed_index,
                itunes_episode=e.itunes_episode,
                part_index=e.part_index,
                group_key=e.group_key,
            )
            for e in found.values()
        ),
        sub.pivot_at,
    )
    rules = filtering.Filters.model_validate_json(sub.filters_json)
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
            image_url=e.image_url,
            gone_from_feed=e.gone_from_feed_at is not None,
            part_index=e.part_index,
            part_total=e.part_total,
            side=side,
            left_out=rules.leave_out(e.title, e.duration_s),
            status=episodes.episode_status(states.get(e.id)),
            position_s=states[e.id].position_s if e.id in states else 0,
            listened_s=states[e.id].listened_s if e.id in states else 0,
            last_played_at=states[e.id].last_played_at if e.id in states else None,
        )
        for e, side in ((found[episode_id], side) for episode_id, side in order)
    ]
