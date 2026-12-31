"""Podcast search, through Apple's public directory."""

from typing import Annotated, Any

import fastapi
import httpx
import pydantic

from podpod.auth import sessions
from podpod.feeds import discover

router = fastapi.APIRouter(prefix="/api/search", tags=["search"])


Country = Annotated[str, fastapi.Query(pattern="^[A-Z]{2}$")]


class SearchResult(pydantic.BaseModel):
    title: str
    author: str | None
    artwork_url: str | None
    # Or a page that announces the feed.
    feed_url: str


def to_results(found: list[dict[str, Any]]) -> list[SearchResult]:
    """Leaves out the shows whose feed can't be found (Apple-only ones): nothing can be done with them."""
    results = {}
    for show in found:
        title, author = show.get("collectionName") or "", show.get("artistName")
        url = show.get("feedUrl") or discover.radio_france_page(title, author or "")
        if url and url not in results:
            artwork_url = show.get("artworkUrl100")
            results[url] = SearchResult(
                title=title or url, author=author, artwork_url=artwork_url, feed_url=url
            )
    return list(results.values())


def creator_id(found: list[dict[str, Any]], feed_url: str) -> int | None:
    """Apple's number for whoever makes this podcast. Some don't have one."""
    return next((show.get("artistId") for show in found if show.get("feedUrl") == feed_url), None)


def named(found: list[dict[str, Any]], creator: str) -> list[dict[str, Any]]:
    return [show for show in found if (show.get("artistName") or "").casefold() == creator.casefold()]


async def _ask_apple(client: httpx.AsyncClient, path: str, params: dict[str, str]) -> list[dict[str, Any]]:
    try:
        response = await client.get(f"https://itunes.apple.com/{path}", params=params)
        response.raise_for_status()
        return response.json()["results"]
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise fastapi.HTTPException(
            fastapi.status.HTTP_502_BAD_GATEWAY, "Search isn't available right now."
        ) from exc


@router.get("")
async def search(
    _user: sessions.CurrentUser,
    request: fastapi.Request,
    q: Annotated[str, fastapi.Query(min_length=2, max_length=200)],
    country: Country = "US",
) -> list[SearchResult]:
    params = {"media": "podcast", "term": q, "country": country, "limit": "25"}
    return to_results(await _ask_apple(request.app.state.http, "search", params))


@router.get("/creator")
async def search_by_creator(
    _user: sessions.CurrentUser,
    request: fastapi.Request,
    name: Annotated[str, fastapi.Query(min_length=1, max_length=200)],
    feed_url: str,
    country: Country = "US",
) -> list[SearchResult]:
    """The podcasts by the creator of the one at ``feed_url``, or else by anyone with this name."""
    client = request.app.state.http
    params = {"media": "podcast", "term": name, "attribute": "artistTerm", "country": country, "limit": "200"}
    found = await _ask_apple(client, "search", params)
    if creator := creator_id(found, feed_url):
        params = {"id": str(creator), "entity": "podcast", "country": country, "limit": "200"}
        return to_results(await _ask_apple(client, "lookup", params))
    return to_results(named(found, name))
