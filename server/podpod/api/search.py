"""Podcast search, through Apple's public directory."""

from typing import Annotated, Any

import fastapi
import httpx
import pydantic

from podpod.auth import sessions
from podpod.feeds import discover

router = fastapi.APIRouter(prefix="/api/search", tags=["search"])


class SearchResult(pydantic.BaseModel):
    title: str
    author: str | None
    artwork_url: str | None
    # Or a page that announces the feed.
    feed_url: str


def to_results(found: list[dict[str, Any]]) -> list[SearchResult]:
    """Leaves out the shows whose feed can't be found (Apple-only ones): nothing can be done with them."""
    results = []
    for show in found:
        title, author = show.get("collectionName") or "", show.get("artistName")
        url = show.get("feedUrl") or discover.radio_france_page(title, author or "")
        if url:
            artwork_url = show.get("artworkUrl100")
            results.append(
                SearchResult(title=title or url, author=author, artwork_url=artwork_url, feed_url=url)
            )
    return results


async def _search_apple(client: httpx.AsyncClient, params: dict[str, str]) -> list[dict[str, Any]]:
    response = await client.get("https://itunes.apple.com/search", params=params)
    response.raise_for_status()
    return response.json()["results"]


@router.get("")
async def search(
    _user: sessions.CurrentUser,
    request: fastapi.Request,
    q: Annotated[str, fastapi.Query(min_length=2, max_length=200)],
    country: Annotated[str, fastapi.Query(pattern="^[A-Z]{2}$")] = "US",
) -> list[SearchResult]:
    params = {"media": "podcast", "term": q, "country": country, "limit": "25"}
    try:
        results = await _search_apple(request.app.state.http, params)
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise fastapi.HTTPException(
            fastapi.status.HTTP_502_BAD_GATEWAY, "Search isn't available right now."
        ) from exc
    return to_results(results)
