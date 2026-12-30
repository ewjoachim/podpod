"""Podcast search, through Apple's public directory."""

from typing import Annotated, Any

import fastapi
import httpx
import pydantic

from podpod.auth import sessions

router = fastapi.APIRouter(prefix="/api/search", tags=["search"])


class SearchResult(pydantic.BaseModel):
    title: str
    author: str | None
    artwork_url: str | None
    feed_url: str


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
    """Shows without a public feed (Apple-only ones) are left out: nothing can be done with them."""
    params = {"media": "podcast", "term": q, "country": country, "limit": "25"}
    try:
        results = await _search_apple(request.app.state.http, params)
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise fastapi.HTTPException(
            fastapi.status.HTTP_502_BAD_GATEWAY, "Search isn't available right now."
        ) from exc
    return [
        SearchResult(
            title=r.get("collectionName") or r["feedUrl"],
            author=r.get("artistName"),
            artwork_url=r.get("artworkUrl100"),
            feed_url=r["feedUrl"],
        )
        for r in results
        if r.get("feedUrl")
    ]
