"""The French names of the categories."""

import fastapi
import httpx
import pytest
from podpod.feeds import categories

pytestmark = pytest.mark.anyio


def _genres(podcasts: str, music: str, history: str) -> dict:
    subgenres = {"1310": {"name": music, "subgenres": {"1524": {"name": history}}}}
    return {"26": {"name": podcasts, "subgenres": subgenres}}


async def test_apple_is_asked_only_about_new_names(app: fastapi.FastAPI) -> None:
    asked, up = [], False
    lists = {
        "us": _genres("Podcasts", "Music", "Music History"),
        "fr": _genres("Podcasts", "Musique", "Histoire de la musique"),
    }

    def apple(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.params["cc"])
        return httpx.Response(200, json=lists[asked[-1]]) if up else httpx.Response(503)

    async with httpx.AsyncClient(transport=httpx.MockTransport(apple)) as client:

        async def french(*names: str) -> dict[str, str | None]:
            return await categories.french_names(app.state.sessionmaker, client, list(names))

        assert await french() == {} and asked == []
        assert await french("Music") == {} and asked == ["us"]
        up = True
        assert await french("Music", "Made up") == {"Music": "Musique", "Made up": None}
        assert await french("Music History", "Made up") == {
            "Music History": "Histoire de la musique",
            "Made up": None,
        }
        assert asked == ["us", "us", "fr"]
        lists["us"]["26"]["subgenres"]["1"] = {"name": "New"}
        lists["fr"]["26"]["subgenres"]["1"] = {"name": "Nouveau"}
        assert await french("New", "Music") == {"New": "Nouveau", "Music": "Musique"}
