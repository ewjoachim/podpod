"""The listening stack, and what a user does with an episode."""

import datetime as dt
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import and_, select

from podpod.audio import AudioError, media_type
from podpod.auth.sessions import CurrentUser
from podpod.db import session_scope, utcnow
from podpod.deps import DB
from podpod.models import Episode, EpisodeState, Feed, Subscription
from podpod.stack import Section, StackEpisode, StackShow, build_stack

router = APIRouter(prefix="/api", tags=["episodes"])

EpisodeStatus = Literal["open", "completed", "played", "dismissed"]


class StackItem(BaseModel):
    episode_id: str
    subscription_id: str
    section: Section
    title: str
    show_title: str | None
    artwork_url: str | None
    pub_date: dt.datetime
    duration_s: int | None
    position_s: float
    listened_s: float
    last_played_at: dt.datetime | None
    trim_start_s: int
    trim_end_s: int
    speed: float | None


class StackOut(BaseModel):
    items: list[StackItem]
    total: int


class StateOut(BaseModel):
    position_s: float
    listened_s: float
    status: EpisodeStatus


class StatePatch(BaseModel):
    """Only the fields that are sent change. Safe to send twice, or late."""

    at: AwareDatetime  # when it happened on the device
    position_s: Annotated[float | None, Field(ge=0)] = None
    listened_s: Annotated[float | None, Field(ge=0)] = None  # total so far, not since last time
    status: EpisodeStatus | None = None


def episode_status(state: EpisodeState | None) -> EpisodeStatus:
    if state is None or state.status is None:
        return "open"
    if state.status == "dismissed":
        return "dismissed"
    return "completed" if state.status_source == "completed" else "played"


async def user_stack(db: DB, user_id: str) -> list[tuple[str, Section]]:
    subs = await db.scalars(
        select(Subscription).where(Subscription.user_id == user_id, Subscription.paused.is_(False))
    )
    shows = {
        s.feed_id: StackShow(id=s.feed_id, rank=s.rank, pivot_at=s.pivot_at, oldest_at=s.oldest_at)
        for s in subs
    }
    rows = await db.execute(
        select(
            Episode.id,
            Episode.feed_id,
            Episode.pub_date,
            Episode.feed_index,
            Episode.itunes_episode,
            Episode.part_index,
            Episode.group_key,
            EpisodeState.listened_s,
            EpisodeState.last_played_at,
            EpisodeState.status,
            EpisodeState.status_source,
            EpisodeState.status_at,
        )
        .outerjoin(EpisodeState, and_(EpisodeState.episode_id == Episode.id, EpisodeState.user_id == user_id))
        .where(Episode.feed_id.in_(shows), Episode.is_video.is_(False))
    )
    return build_stack(
        shows.values(),
        [
            StackEpisode(
                id=r.id,
                show_id=r.feed_id,
                pub_date=r.pub_date,
                feed_index=r.feed_index,
                itunes_episode=r.itunes_episode,
                part_index=r.part_index,
                group_key=r.group_key,
                listened_s=r.listened_s or 0,
                last_played_at=r.last_played_at,
                status=r.status,
                completed_at=r.status_at if r.status_source == "completed" else None,
            )
            for r in rows
        ],
    )


@router.get("/stack")
async def get_stack(user: CurrentUser, db: DB, limit: Annotated[int, Query(ge=1, le=200)] = 50) -> StackOut:
    stack = await user_stack(db, user.id)
    shown = dict(stack[:limit])
    rows = await db.execute(
        select(Episode, Feed.title, Feed.artwork_url, Subscription, EpisodeState)
        .join(Feed, Feed.id == Episode.feed_id)
        .join(Subscription, and_(Subscription.feed_id == Feed.id, Subscription.user_id == user.id))
        .outerjoin(EpisodeState, and_(EpisodeState.episode_id == Episode.id, EpisodeState.user_id == user.id))
        .where(Episode.id.in_(shown))
    )
    items = {
        episode.id: StackItem(
            episode_id=episode.id,
            subscription_id=sub.id,
            section=shown[episode.id],
            title=episode.title,
            show_title=show_title,
            artwork_url=artwork_url,
            pub_date=episode.pub_date,
            duration_s=episode.duration_s,
            position_s=state.position_s if state else 0,
            listened_s=state.listened_s if state else 0,
            last_played_at=state.last_played_at if state else None,
            trim_start_s=sub.trim_start_s,
            trim_end_s=sub.trim_end_s,
            speed=sub.speed,
        )
        for episode, show_title, artwork_url, sub, state in rows
    }
    return StackOut(items=[items[i] for i in shown], total=len(stack))


async def require_episode(db: DB, user_id: str, episode_id: str) -> Episode:
    """The episode, if it belongs to a podcast the user subscribes to."""
    episode = await db.scalar(
        select(Episode)
        .join(Subscription, Subscription.feed_id == Episode.feed_id)
        .where(Episode.id == episode_id, Subscription.user_id == user_id)
    )
    if episode is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such episode")
    return episode


@router.patch("/episodes/{episode_id}/state")
async def update_state(episode_id: str, patch: StatePatch, user: CurrentUser, db: DB) -> StateOut:
    await require_episode(db, user.id, episode_id)
    state = await db.get(EpisodeState, (user.id, episode_id))
    if state is None:
        state = EpisodeState(user_id=user.id, episode_id=episode_id, position_s=0, listened_s=0)
        db.add(state)
    at = min(patch.at, utcnow())  # a device whose clock is ahead must not win forever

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
        state.status = {"open": None, "completed": "played"}.get(patch.status, patch.status)
        state.status_source = (
            None if patch.status == "open" else "completed" if patch.status == "completed" else "manual"
        )
        state.status_at = at
    await db.flush()
    return StateOut(position_s=state.position_s, listened_s=state.listened_s, status=episode_status(state))


@router.get("/episodes/{episode_id}/audio", response_class=FileResponse)
async def get_audio(episode_id: str, user: CurrentUser, request: Request) -> FileResponse:
    """The server's copy. If it isn't there yet, the answer waits for the download."""
    async with session_scope(request.app.state.sessionmaker) as db:
        episode = await require_episode(db, user.id, episode_id)
    try:
        path = await request.app.state.audio.ensure(episode_id)
    except AudioError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return FileResponse(
        path, media_type=media_type(episode), headers={"Cache-Control": "private, max-age=3600"}
    )
