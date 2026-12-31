"""What a podcast is about, whether it's followed or not."""

import datetime as dt

import fastapi
import pydantic
import sqlalchemy as sa

from podpod import db, models
from podpod.auth import sessions
from podpod.feeds import categories, notes, parse, refresh

router = fastapi.APIRouter(prefix="/api/podcasts", tags=["podcasts"])

LATEST = 5


class LatestEpisode(pydantic.BaseModel):
    title: str
    pub_date: dt.datetime | None
    duration_s: int | None


class CategoryOut(pydantic.BaseModel):
    name: str
    french: str | None = None


class PodcastOut(pydantic.BaseModel):
    feed_url: str
    title: str | None
    author: str | None
    artwork_url: str | None
    link: str | None
    description_html: str | None
    categories: list[CategoryOut]
    latest: list[LatestEpisode]
    # Set when the user follows it.
    subscription_id: str | None


def _to_out(
    url: str,
    feed: models.Feed | parse.ParsedFeed,
    latest: list[models.Episode] | list[parse.ParsedEpisode],
    subscription_id: str | None,
) -> PodcastOut:
    return PodcastOut(
        feed_url=url,
        title=feed.title,
        author=feed.author,
        artwork_url=feed.artwork_url,
        link=feed.link if (feed.link or "").startswith(("http://", "https://")) else None,
        description_html=notes.to_html(feed.description) if feed.description else None,
        categories=[CategoryOut(name=name) for name in feed.categories or []],
        latest=[LatestEpisode.model_validate(ep, from_attributes=True) for ep in latest],
        subscription_id=subscription_id,
    )


def _newest(episodes: list[parse.ParsedEpisode]) -> list[parse.ParsedEpisode]:
    oldest = dt.datetime.min.replace(tzinfo=dt.UTC)
    return sorted(episodes, key=lambda ep: ep.pub_date or oldest, reverse=True)[:LATEST]


@router.get("")
async def get_podcast(url: str, user: sessions.CurrentUser, request: fastapi.Request) -> PodcastOut:
    podcast = await _find(url, user, request)
    french = await categories.french_names(
        request.app.state.sessionmaker, request.app.state.http, [c.name for c in podcast.categories]
    )
    translated = [CategoryOut(name=c.name, french=french.get(c.name)) for c in podcast.categories]
    return podcast.model_copy(update={"categories": translated})


async def _find(url: str, user: models.User, request: fastapi.Request) -> PodcastOut:
    """Opens the feed when nobody follows it yet, but doesn't store it."""
    maker = request.app.state.sessionmaker

    async def known(urls: set[str]) -> PodcastOut | None:
        async with db.session_scope(maker) as session:
            feed = await session.scalar(sa.select(models.Feed).where(models.Feed.url.in_(urls)))
            if feed is None:
                return None
            episodes = await session.scalars(
                sa.select(models.Episode)
                .where(models.Episode.feed_id == feed.id)
                .order_by(models.Episode.pub_date.desc())
                .limit(LATEST)
            )
            subscription_id = await session.scalar(
                sa.select(models.Subscription.id).where(
                    models.Subscription.user_id == user.id, models.Subscription.feed_id == feed.id
                )
            )
            return _to_out(feed.url, feed, list(episodes), subscription_id)

    try:
        url = refresh.normalize_feed_url(url)
        if podcast := await known({url}):
            return podcast
        opened = await refresh.open_feed(request.app.state.http, url)
    except refresh.FeedError as exc:
        raise fastapi.HTTPException(fastapi.status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return await known(opened.urls) or _to_out(
        opened.fetched.moved_to or opened.url, opened.parsed, _newest(opened.parsed.episodes), None
    )
