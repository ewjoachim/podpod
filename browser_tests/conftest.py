import collections.abc
import os
import pathlib
import shutil
import socket
import subprocess
import time

import httpx
import pytest
from playwright import sync_api
from podpod.auth import sessions

from . import fakeapp

ROOT = pathlib.Path(__file__).parent.parent
DIST = ROOT / "web" / "dist"

sync_api.expect.set_options(timeout=15_000)


class Server:
    """The app in its own process, so that a test can stop it and start it again."""

    def __init__(self, directory: pathlib.Path, database: pathlib.Path) -> None:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.url = f"http://localhost:{self.port}"
        shutil.copy(database, directory / "podpod.db")
        self.env = os.environ | {
            "PODPOD_SECRET_KEY": "browser-tests",
            "PODPOD_PUBLIC_URL": self.url,
            "PODPOD_DATABASE_PATH": str(directory / "podpod.db"),
            "PODPOD_AUDIO_DIR": str(directory / "audio"),
            "PODPOD_STATIC_DIR": str(DIST),
            "PODPOD_BACKGROUND_JOBS": "false",
            "PYTHONPATH": os.pathsep.join([str(ROOT), str(ROOT / "server")]),
        }

    def start(self) -> None:
        command = ["granian", "--interface", "asgi", "--factory", "--port", str(self.port)]
        command += ["--workers-kill-timeout", "5"]
        self.process = subprocess.Popen([*command, "browser_tests.fakeapp:create_app"], env=self.env)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                httpx.get(f"{self.url}/healthz").raise_for_status()
            except httpx.HTTPError:
                time.sleep(0.1)
            else:
                return
        raise TimeoutError("the server didn't start")

    def stop(self) -> None:
        self.process.terminate()
        self.process.wait(20)


@pytest.fixture(scope="session")
def empty_database(tmp_path_factory: pytest.TempPathFactory) -> pathlib.Path:
    """Creating one takes a second: each test gets a copy."""
    path = tmp_path_factory.mktemp("database") / "podpod.db"
    env = os.environ | {"PODPOD_SECRET_KEY": "browser-tests", "PODPOD_DATABASE_PATH": str(path)}
    subprocess.run(["podpod", "migrate"], env=env, check=True)
    return path


@pytest.fixture
def server(tmp_path: pathlib.Path, empty_database: pathlib.Path) -> collections.abc.Iterator[Server]:
    if not (DIST / "index.html").exists():
        pytest.fail("Build the web app first: cd web && npm run build")
    server = Server(tmp_path, empty_database)
    server.start()
    yield server
    server.stop()


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args: dict) -> dict:
    return browser_type_launch_args | {
        "args": ["--autoplay-policy=no-user-gesture-required", "--mute-audio"],
    }


@pytest.fixture
def browser_context_args(browser_context_args: dict, server: Server) -> dict:
    return browser_context_args | {"base_url": server.url, "viewport": {"width": 390, "height": 844}}


@pytest.fixture
def context(context: sync_api.BrowserContext, server: Server) -> sync_api.BrowserContext:
    """Signed in, and subscribed to every show from its beginning."""
    context.add_cookies([{"name": sessions.COOKIE_NAME, "value": fakeapp.SESSION_TOKEN, "url": server.url}])
    for show in fakeapp.SHOWS:
        body = {"url": f"http://{show}.test/feed.xml", "start": "beginning"}
        response = context.request.post("/api/subscriptions", data=body, headers={"Origin": server.url})
        assert response.ok, response.text()
    return context


@pytest.fixture
def page(page: sync_api.Page) -> collections.abc.Iterator[sync_api.Page]:
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    yield page
    assert errors == []
