"""Request-scoped dependencies: settings, database session."""

import collections.abc
from typing import Annotated

import fastapi
from sqlalchemy.ext import asyncio as sa_asyncio

from podpod import db, settings


def get_settings(request: fastapi.Request) -> settings.Settings:
    return request.app.state.settings


async def get_db(request: fastapi.Request) -> collections.abc.AsyncIterator[sa_asyncio.AsyncSession]:
    async with db.session_scope(request.app.state.sessionmaker) as session:
        # FastAPI runs yield-dependencies to completion (it calls aclose()), so the
        # transaction commits or rolls back deterministically.
        yield session  # ruff: ignore[yield-in-context-manager-in-async-generator]


SettingsDep = Annotated[settings.Settings, fastapi.Depends(get_settings)]
DB = Annotated[sa_asyncio.AsyncSession, fastapi.Depends(get_db)]
