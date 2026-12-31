"""The French names of Apple's podcast categories. Feeds only have the English ones."""

import logging

import httpx
import pydantic
import sqlalchemy as sa
from sqlalchemy.dialects import sqlite
from sqlalchemy.ext import asyncio as sa_asyncio

from podpod import db, models

logger = logging.getLogger(__name__)

APPLE_URL = "https://itunes.apple.com/WebObjects/MZStoreServices.woa/ws/genres"
PODCASTS = "26"


class Genre(pydantic.BaseModel):
    name: str
    subgenres: dict[str, Genre] = {}


_GENRES = pydantic.TypeAdapter(dict[str, Genre])


def names_by_id(genres: dict[str, Genre]) -> dict[str, str]:
    names = {}
    for number, genre in genres.items():
        names[number] = genre.name
        names |= names_by_id(genre.subgenres)
    return names


async def _ask_apple(client: httpx.AsyncClient, country: str) -> dict[str, str]:
    response = await client.get(APPLE_URL, params={"id": PODCASTS, "cc": country}, timeout=5)
    response.raise_for_status()
    return names_by_id(_GENRES.validate_json(response.content))


async def french_names(
    maker: sa_asyncio.async_sessionmaker[sa_asyncio.AsyncSession], client: httpx.AsyncClient, names: list[str]
) -> dict[str, str | None]:
    """Asks Apple when a name is new. The ones Apple doesn't know are stored too, to ask only once."""

    async def stored() -> dict[str, str | None]:
        async with db.session_scope(maker) as session:
            rows = await session.scalars(sa.select(models.Category).where(models.Category.name.in_(names)))
            return {row.name: row.french for row in rows}

    known = await stored()
    if known.keys() >= set(names):
        return known
    try:
        english, french = await _ask_apple(client, "us"), await _ask_apple(client, "fr")
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("couldn't get Apple's categories: %s", exc)
        return known
    found = dict.fromkeys(names) | {name: french.get(number) for number, name in english.items()}
    insert = sqlite.insert(models.Category)
    async with db.session_scope(maker) as session:
        await session.execute(
            insert.on_conflict_do_update(
                index_elements=[models.Category.name], set_={"french": insert.excluded.french}
            ),
            [{"name": name, "french": translation} for name, translation in found.items()],
        )
    return await stored()
