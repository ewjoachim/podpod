"""Request-scoped dependencies: settings, database session."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from podpod.db import session_scope
from podpod.settings import Settings


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    async with session_scope(request.app.state.sessionmaker) as session:
        # FastAPI runs yield-dependencies to completion (it calls aclose()), so the
        # transaction commits or rolls back deterministically.
        yield session  # ruff: ignore[yield-in-context-manager-in-async-generator]


SettingsDep = Annotated[Settings, Depends(get_settings)]
DB = Annotated[AsyncSession, Depends(get_db)]
