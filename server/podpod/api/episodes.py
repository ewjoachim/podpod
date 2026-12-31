"""The listening stack, and what a user does with an episode."""

import datetime as dt
from typing import Annotated, Any, Literal

import fastapi
import fastapi.responses
import pydantic
import sqlalchemy as sa

from podpod import audio, db, deps, filtering, models, stack
from podpod.auth import sessions
from podpod.feeds import notes

router = fastapi.APIRouter(prefix="/api", tags=["episodes"])

EpisodeStatus = Literal["open", "completed", "played"]


class PlayableOut(pydantic.BaseModel):
    episode_id: str
    subscription_id: str
    title: str
    show_title: str | None
    artwork_url: str | None  # the podcast's
    image_url: str | None  # the episode's own
    pub_date: dt.datetime
    duration_s: int | None
    position_s: float
    listened_s: float
    last_played_at: dt.datetime | None
    trim_start_s: int
    trim_end_s: int
    speed: float | None


class StackItem(PlayableOut):
    section: stack.Section


class EpisodeDetails(PlayableOut):
    status: EpisodeStatus
    is_video: bool
    paused: bool
    description_html: str | None


class StackOut(pydantic.BaseModel):
    items: list[StackItem]
    total: int


class StateOut(pydantic.BaseModel):
    position_s: float
    listened_s: float
    status: EpisodeStatus


class StatePatch(pydantic.BaseModel):
    """Only the fields that are sent change. Safe to send twice, or late."""

    at: pydantic.AwareDatetime  # when it happened on the device
    position_s: Annotated[float | None, pydantic.Field(ge=0)] = None
    listened_s: Annotated[float | None, pydantic.Field(ge=0)] = None  # total so far, not since last time
    status: EpisodeStatus | None = None
    play_next: bool | None = None


def episode_status(state: models.EpisodeState | None) -> EpisodeStatus:
    if state is None or state.status is None:
        return "open"
    return "completed" if state.status_source == "completed" else "played"


async def user_stack(session: deps.DB, user_id: str) -> list[tuple[str, stack.Section]]:
    subs = await session.scalars(
        sa.select(models.Subscription).where(
            models.Subscription.user_id == user_id, models.Subscription.paused.is_(False)
        )
    )
    subs = list(subs)
    rules = {s.feed_id: filtering.Filters.model_validate_json(s.filters_json) for s in subs}
    shows = {s.feed_id: stack.StackShow(id=s.feed_id, rank=s.rank, pivot_at=s.pivot_at) for s in subs}
    rows = await session.execute(
        sa.select(
            models.Episode.id,
            models.Episode.feed_id,
            models.Episode.title,
            models.Episode.duration_s,
            models.Episode.pub_date,
            models.Episode.feed_index,
            models.Episode.itunes_episode,
            models.Episode.part_index,
            models.Episode.group_key,
            models.EpisodeState.listened_s,
            models.EpisodeState.last_played_at,
            models.EpisodeState.status,
            models.EpisodeState.status_source,
            models.EpisodeState.status_at,
            models.EpisodeState.play_next_at,
            models.EpisodeState.own_series,
        )
        .outerjoin(
            models.EpisodeState,
            sa.and_(
                models.EpisodeState.episode_id == models.Episode.id, models.EpisodeState.user_id == user_id
            ),
        )
        .where(models.Episode.feed_id.in_(shows), models.Episode.is_video.is_(False))
    )
    return stack.build_stack(
        shows.values(),
        [
            stack.StackEpisode(
                id=r.id,
                show_id=r.feed_id,
                pub_date=r.pub_date,
                feed_index=r.feed_index,
                itunes_episode=r.itunes_episode,
                group_key=key,
                part_index=index,
                listened_s=r.listened_s or 0,
                last_played_at=r.last_played_at,
                status=r.status,
                completed_at=r.status_at if r.status_source == "completed" else None,
                play_next_at=r.play_next_at,
                left_out=rules[r.feed_id].leave_out(r.title, r.duration_s),
            )
            for r in rows
            for key, index in [stack.series_of(r.group_key, r.part_index, r.own_series)]
        ],
    )


def _playables(
    user_id: str,
) -> sa.Select[models.Episode, models.Feed, models.Subscription, models.EpisodeState]:
    """The episodes of the podcasts the user subscribes to."""
    return (
        sa.select(models.Episode, models.Feed, models.Subscription, models.EpisodeState)
        .join(models.Feed, models.Feed.id == models.Episode.feed_id)
        .join(
            models.Subscription,
            sa.and_(models.Subscription.feed_id == models.Feed.id, models.Subscription.user_id == user_id),
        )
        .outerjoin(
            models.EpisodeState,
            sa.and_(
                models.EpisodeState.episode_id == models.Episode.id, models.EpisodeState.user_id == user_id
            ),
        )
    )


def _playable(
    episode: models.Episode, feed: models.Feed, sub: models.Subscription, state: models.EpisodeState | None
) -> dict[str, Any]:
    """The fields of ``PlayableOut``."""
    return {
        "episode_id": episode.id,
        "subscription_id": sub.id,
        "title": episode.title,
        "show_title": feed.title,
        "artwork_url": feed.artwork_url,
        "image_url": episode.image_url,
        "pub_date": episode.pub_date,
        "duration_s": episode.duration_s,
        "position_s": state.position_s if state else 0,
        "listened_s": state.listened_s if state else 0,
        "last_played_at": state.last_played_at if state else None,
        "trim_start_s": sub.trim_start_s,
        "trim_end_s": sub.trim_end_s,
        "speed": sub.speed,
    }


@router.get("/stack")
async def get_stack(
    user: sessions.CurrentUser, session: deps.DB, limit: Annotated[int, fastapi.Query(ge=1, le=200)] = 50
) -> StackOut:
    stack = await user_stack(session, user.id)
    shown = dict(stack[:limit])
    rows = await session.execute(_playables(user.id).where(models.Episode.id.in_(shown)))
    items = {
        episode.id: StackItem(section=shown[episode.id], **_playable(episode, feed, sub, state))
        for episode, feed, sub, state in rows
    }
    return StackOut(items=[items[i] for i in shown], total=len(stack))


async def require_episode(session: deps.DB, user_id: str, episode_id: str) -> models.Episode:
    """The episode, if it belongs to a podcast the user subscribes to."""
    episode = await session.scalar(
        sa.select(models.Episode)
        .join(models.Subscription, models.Subscription.feed_id == models.Episode.feed_id)
        .where(models.Episode.id == episode_id, models.Subscription.user_id == user_id)
    )
    if episode is None:
        raise fastapi.HTTPException(fastapi.status.HTTP_404_NOT_FOUND, "no such episode")
    return episode


@router.get("/episodes/{episode_id}")
async def get_episode(episode_id: str, user: sessions.CurrentUser, session: deps.DB) -> EpisodeDetails:
    rows = await session.execute(_playables(user.id).where(models.Episode.id == episode_id))
    row = rows.one_or_none()
    if row is None:
        raise fastapi.HTTPException(fastapi.status.HTTP_404_NOT_FOUND, "no such episode")
    episode, feed, sub, state = row
    return EpisodeDetails(
        status=episode_status(state),
        is_video=episode.is_video,
        paused=sub.paused,
        description_html=notes.to_html(episode.description) if episode.description else None,
        **_playable(episode, feed, sub, state),
    )


def apply_patch(state: models.EpisodeState, patch: StatePatch, *, now: dt.datetime) -> None:
    """Update ``state``. For the position and the status, the latest change wins, whatever order they arrive in."""
    at = min(patch.at, now)  # a device whose clock is ahead must not win forever

    if patch.position_s is not None and (state.position_at is None or at >= state.position_at):
        state.position_s, state.position_at = patch.position_s, at
    if patch.listened_s is not None:
        state.listened_s = max(state.listened_s, patch.listened_s)
        state.last_played_at = max(state.last_played_at or at, at)
    if patch.status is not None and (state.status_at is None or at >= state.status_at):
        if patch.status == "open" and state.status_source == "completed":
            # Listening again from the start, not from the last second.
            state.position_s = state.listened_s = 0
            state.position_at = at
        state.status = None if patch.status == "open" else "played"
        state.status_source = (
            None if patch.status == "open" else "completed" if patch.status == "completed" else "manual"
        )
        state.status_at = at
    if patch.play_next is not None:
        state.play_next_at = at if patch.play_next else None


@router.patch("/episodes/{episode_id}/state")
async def update_state(
    episode_id: str, patch: StatePatch, user: sessions.CurrentUser, session: deps.DB
) -> StateOut:
    await require_episode(session, user.id, episode_id)
    state = await session.get(models.EpisodeState, (user.id, episode_id))
    if state is None:
        state = models.EpisodeState(user_id=user.id, episode_id=episode_id, position_s=0, listened_s=0)
        session.add(state)
    apply_patch(state, patch, now=db.utcnow())
    await session.flush()
    return StateOut(position_s=state.position_s, listened_s=state.listened_s, status=episode_status(state))


@router.get("/episodes/{episode_id}/audio", response_class=fastapi.responses.FileResponse)
async def get_audio(
    episode_id: str, user: sessions.CurrentUser, request: fastapi.Request
) -> fastapi.responses.FileResponse:
    """The server's copy. If it isn't there yet, the answer waits for the download."""
    async with db.session_scope(request.app.state.sessionmaker) as session:
        episode = await require_episode(session, user.id, episode_id)
    try:
        path = await request.app.state.audio.ensure(episode_id)
    except audio.AudioError as exc:
        raise fastapi.HTTPException(fastapi.status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return fastapi.responses.FileResponse(
        path, media_type=audio.media_type(episode), headers={"Cache-Control": "private, max-age=3600"}
    )
