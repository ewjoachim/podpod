"""The server's copy of each episode.

Every device plays this copy rather than the podcast's: hosts insert different ads in every
download, so a position saved on one device would be wrong on another (docs/DESIGN.md §5).

The files on disk are the only state. A file's access time is set explicitly when it's used.
"""

import datetime as dt
import logging
import mimetypes
import os
import time
from collections import defaultdict
from collections.abc import Collection, Iterable
from pathlib import Path
from urllib.parse import urlsplit

import anyio
import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from podpod.db import session_scope
from podpod.models import Episode
from podpod.net.guard import ResponseTooLargeError, iter_limited

logger = logging.getLogger(__name__)

MAX_AUDIO_BYTES = 1024**3
KEEP_UNUSED = dt.timedelta(days=1)
RETRY_AFTER_S = 3600


class AudioError(Exception):
    """The episode's audio couldn't be fetched. The message is safe to show to the user."""


def media_type(episode: Episode) -> str:
    declared = episode.enclosure_type or ""
    if declared.startswith("audio/"):
        return declared
    guessed, _ = mimetypes.guess_type(urlsplit(episode.enclosure_url).path)
    return guessed if guessed and guessed.startswith("audio/") else "audio/mpeg"


class AudioStore:
    def __init__(
        self, directory: Path, maker: async_sessionmaker[AsyncSession], client: httpx.AsyncClient
    ) -> None:
        self.directory = directory
        self._maker = maker
        self._client = client
        self._locks: dict[str, anyio.Lock] = defaultdict(anyio.Lock)
        self._failed_at: dict[str, float] = {}

    def path(self, episode_id: str) -> Path:
        return self.directory / episode_id

    async def ensure(self, episode_id: str) -> Path:
        """The path of the server's copy, downloading it first if needed."""
        path = self.path(episode_id)
        async with self._locks[episode_id]:
            if not path.exists():
                await self._download(episode_id, path)
        # Not the modification time: the ETag depends on it, and players rely on that to resume.
        os.utime(path, (time.time(), path.stat().st_mtime))
        return path

    async def _download(self, episode_id: str, path: Path) -> None:
        async with session_scope(self._maker) as db:
            url = (await db.get_one(Episode, episode_id)).enclosure_url
        self.directory.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".part")
        try:
            async with self._client.stream("GET", url) as response:
                if response.status_code != 200:
                    raise AudioError(f"Couldn't fetch the audio: HTTP {response.status_code}")
                if response.headers.get("content-type", "").startswith("text/"):
                    raise AudioError("Couldn't fetch the audio: got a web page instead")
                async with await anyio.open_file(partial, "wb") as file:
                    async for chunk in iter_limited(response, MAX_AUDIO_BYTES):
                        await file.write(chunk)
            partial.rename(path)
        except (httpx.HTTPError, ResponseTooLargeError) as exc:
            raise AudioError(f"Couldn't fetch the audio: {exc or type(exc).__name__}") from exc
        finally:
            partial.unlink(missing_ok=True)

    async def prefetch(self, episode_ids: Iterable[str]) -> None:
        for episode_id in episode_ids:
            recently = time.monotonic() - self._failed_at.get(episode_id, -RETRY_AFTER_S) < RETRY_AFTER_S
            if recently or self.path(episode_id).exists():
                continue
            try:
                await self.ensure(episode_id)
            except AudioError as exc:
                self._failed_at[episode_id] = time.monotonic()
                logger.info("prefetching episode %s failed: %s", episode_id, exc)

    def evict(self, keep: Collection[str]) -> None:
        """Delete copies nobody needs and nobody has played for a while."""
        if not self.directory.exists():
            return
        oldest = time.time() - KEEP_UNUSED.total_seconds()
        for path in self.directory.iterdir():
            if path.stem not in keep and path.stat().st_atime < oldest:
                path.unlink(missing_ok=True)
