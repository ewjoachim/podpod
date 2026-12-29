import asyncio

import pytest
from podpod.main import create_app
from podpod.settings import Settings

pytestmark = pytest.mark.anyio


async def test_stopping_during_a_database_call_leaves_nothing_behind(settings: Settings) -> None:
    """A task that never ends would keep the process from exiting."""
    settings = settings.model_copy(update={"background_jobs": True})
    before = asyncio.all_tasks()
    for tenths_of_ms in range(0, 100, 4):
        app = create_app(settings)
        async with app.router.lifespan_context(app):
            await asyncio.sleep(tenths_of_ms / 10_000)
    left = asyncio.all_tasks() - before
    if left:
        _, left = await asyncio.wait(left, timeout=1)
    assert not left
