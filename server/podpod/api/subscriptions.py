"""Subscriptions: add a feed, list, reorder, change settings, list a feed's episodes."""

import collections
import datetime as dt
import uuid
from typing import Annotated, Literal

import fastapi
import pydantic
import sqlalchemy as sa
from sqlalchemy import orm

from podpod import db, deps, filtering, models, ranking, stack
from podpod.api import episodes
from podpod.auth import sessions
from podpod.feeds import notes, refresh

router = fastapi.APIRouter(prefix="/api/subscriptions", tags=["subscriptions"])


def _excerpt(description: str | None) -> str | None:
    return notes.excerpt(description) if description else None


class FeedOut(pydantic.BaseModel):
    id: str
    url: str
    title: str | None
    author: str | None
    artwork_url: str | None
    link: str | None
    description: Annotated[str | None, pydantic.AfterValidator(_excerpt)]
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
    # Left to play: neither videos nor what the filters leave out.
    following_count: int
    backlog_count: int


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


class SeriesPut(pydantic.BaseModel):
    episode_ids: Annotated[list[str], pydantic.Field(min_length=1, max_length=1000)]
    together: bool  # False: each on its own, whatever their titles say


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
    series: str | None  # the same for all its parts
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
            models.Episode.part_index,
            models.Episode.is_video,
            models.EpisodeState.status,
            models.EpisodeState.own_series,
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
    series = [stack.series_of(r.group_key, r.part_index, r.own_series)[0] for r in rows]
    followed_series = {
        (r.id, key)
        for r, key in zip(rows, series, strict=True)
        if key and stack.side_of(r.pub_date, pivots[r.id]) == "new"
    }
    unplayed = [
        (r, key)
        for r, key in zip(rows, series, strict=True)
        if r.status is None and not r.is_video and not rules[r.id].leave_out(r.title, r.duration_s)
    ]
    episode_counts = collections.Counter(r.id for r in rows)
    unplayed_counts = collections.Counter(r.id for r, _ in unplayed)
    following_counts = collections.Counter(
        r.id
        for r, key in unplayed
        if (r.id, key) in followed_series or stack.side_of(r.pub_date, pivots[r.id]) == "new"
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
            following_count=following_counts[s.id],
            backlog_count=unplayed_counts[s.id] - following_counts[s.id],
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
    series = {
        e.id: stack.series_of(e.group_key, e.part_index, states[e.id].own_series if e.id in states else None)
        for e in found.values()
    }
    order = stack.show_order(
        (
            stack.StackEpisode(
                id=e.id,
                show_id=e.feed_id,
                pub_date=e.pub_date,
                feed_index=e.feed_index,
                itunes_episode=e.itunes_episode,
                group_key=series[e.id][0],
                part_index=series[e.id][1],
            )
            for e in found.values()
        ),
        sub.pivot_at,
    )
    own = collections.defaultdict(list)
    for episode_id, _ in order:
        key, index = series[episode_id]
        if key and index is None:
            own[key].append(episode_id)
    parts = {e.id: (series[e.id][1], e.part_total if series[e.id][1] else None) for e in found.values()} | {
        episode_id: (n, len(members)) for members in own.values() for n, episode_id in enumerate(members, 1)
    }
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
            series=series[e.id][0],
            part_index=parts[e.id][0],
            part_total=parts[e.id][1],
            side=side,
            left_out=rules.leave_out(e.title, e.duration_s),
            status=episodes.episode_status(states.get(e.id)),
            position_s=states[e.id].position_s if e.id in states else 0,
            listened_s=states[e.id].listened_s if e.id in states else 0,
            last_played_at=states[e.id].last_played_at if e.id in states else None,
        )
        for e, side in ((found[episode_id], side) for episode_id, side in order)
    ]


@router.put("/{subscription_id}/series", status_code=fastapi.status.HTTP_204_NO_CONTENT)
async def put_series(
    subscription_id: str, body: SeriesPut, user: sessions.CurrentUser, session: deps.DB
) -> None:
    """Make one series of these episodes, or take them out of theirs."""
    sub = await _get(session, user, subscription_id)
    ids = set(body.episode_ids)
    rows = await session.execute(
        sa.select(models.Episode.id, models.EpisodeState)
        .outerjoin(
            models.EpisodeState,
            sa.and_(
                models.EpisodeState.episode_id == models.Episode.id, models.EpisodeState.user_id == user.id
            ),
        )
        .where(models.Episode.feed_id == sub.feed_id, models.Episode.id.in_(ids))
    )
    states = {episode_id: state for episode_id, state in rows}
    if states.keys() != ids:
        raise fastapi.HTTPException(fastapi.status.HTTP_404_NOT_FOUND, "no such episode")
    own_series = uuid.uuid4().hex if body.together else ""
    missing = [
        models.EpisodeState(user_id=user.id, episode_id=episode_id, position_s=0, listened_s=0)
        for episode_id, state in states.items()
        if state is None
    ]
    session.add_all(missing)
    for state in [*filter(None, states.values()), *missing]:
        state.own_series = own_series
