"""Fetching feeds through the SSRF guard, with conditional GET and permanent-redirect tracking."""

from dataclasses import dataclass

import httpx

from podpod.net.guard import ResponseTooLargeError, read_limited

MAX_FEED_BYTES = 20 * 1024 * 1024
PERMANENT = frozenset({301, 308})


class FeedFetchError(Exception):
    pass


@dataclass(frozen=True)
class NotModified:
    pass


@dataclass(frozen=True)
class Fetched:
    body: bytes
    etag: str | None
    last_modified: str | None
    # Set when every redirect hop was permanent: the feed moved, store the new URL.
    moved_to: str | None


async def fetch_feed(
    client: httpx.AsyncClient, url: str, *, etag: str | None = None, last_modified: str | None = None
) -> Fetched | NotModified:
    headers = {"Accept": "application/rss+xml, application/xml;q=0.9, */*;q=0.5"}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified
    try:
        async with client.stream("GET", url, headers=headers) as response:
            if response.status_code == 304:
                return NotModified()
            if response.status_code >= 400:
                msg = f"HTTP {response.status_code}"
                raise FeedFetchError(msg)
            body = await read_limited(response, MAX_FEED_BYTES)
            moved = bool(response.history) and all(r.status_code in PERMANENT for r in response.history)
            return Fetched(
                body=body,
                etag=response.headers.get("etag"),
                last_modified=response.headers.get("last-modified"),
                moved_to=str(response.url) if moved else None,
            )
    except ResponseTooLargeError as exc:
        msg = f"feed too large ({exc})"
        raise FeedFetchError(msg) from exc
    except httpx.HTTPError as exc:
        raise FeedFetchError(str(exc) or type(exc).__name__) from exc
