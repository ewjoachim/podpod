"""ASGI app factory. Run with: granian --interface asgi --factory podpod.main:create_app"""

import collections.abc
import contextlib
import datetime as dt

import anyio
import fastapi
import fastapi.responses
import sqlalchemy as sa
from starlette import types
from starlette.middleware import sessions

from podpod import audio, db, jobs, settings, web
from podpod.api import admin, episodes, me, podcasts, search, subscriptions
from podpod.auth import routes as auth_routes
from podpod.net import guard

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


class OriginCheckMiddleware:
    """CSRF defence on top of SameSite=Lax: state-changing requests must come from our origin."""

    def __init__(self, app: types.ASGIApp, allowed_origin: str) -> None:
        self.app = app
        self.allowed_origin = allowed_origin.encode()

    async def __call__(self, scope: types.Scope, receive: types.Receive, send: types.Send) -> None:
        if scope["type"] == "http" and scope["method"] not in SAFE_METHODS:
            origin = dict(scope["headers"]).get(b"origin")
            if origin != self.allowed_origin:
                response = fastapi.responses.JSONResponse(
                    {"detail": "cross-origin request refused"}, status_code=403
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


def create_app(config: settings.Settings | None = None) -> fastapi.FastAPI:
    config = config or settings.get_settings()

    @contextlib.asynccontextmanager
    async def lifespan(app: fastapi.FastAPI) -> collections.abc.AsyncGenerator[None]:
        engine = db.make_engine(config.database_path)
        app.state.engine = engine
        app.state.sessionmaker = db.make_sessionmaker(engine)
        # Every outgoing fetch of a user-supplied URL goes through the SSRF guard.
        app.state.http = getattr(app.state, "http", None) or guard.make_client()
        app.state.audio = audio.AudioStore(config.audio_dir, app.state.sessionmaker, app.state.http)
        try:
            async with anyio.create_task_group() as tg:
                if config.background_jobs:
                    every = dt.timedelta(minutes=config.feed_refresh_minutes)
                    maker, store = app.state.sessionmaker, app.state.audio
                    tg.start_soon(
                        jobs.run_forever, lambda: jobs.refresh_due_feeds(maker, app.state.http, every)
                    )
                    tg.start_soon(jobs.run_forever, lambda: jobs.prefetch_audio(maker, store))
                yield
                tg.cancel_scope.cancel()
        finally:
            await app.state.http.aclose()
            await engine.dispose()

    app = fastapi.FastAPI(title="PodPod", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.settings = config
    app.state.oauth = auth_routes.build_oauth(config)

    app.add_middleware(
        sessions.SessionMiddleware,
        secret_key=config.secret_key.get_secret_value(),
        session_cookie="podpod_login",
        max_age=600,
        path="/auth",
        same_site="lax",
        https_only=config.secure_cookies,
    )
    app.add_middleware(OriginCheckMiddleware, allowed_origin=config.public_url)

    @app.get("/healthz", include_in_schema=False)
    async def healthz(request: fastapi.Request) -> fastapi.responses.PlainTextResponse:
        """No auth, no side effects: the app booted and SQLite answers. Drives image rollback."""
        async with request.app.state.engine.connect() as conn:
            await conn.execute(sa.text("SELECT 1"))
        return fastapi.responses.PlainTextResponse("ok")

    app.include_router(auth_routes.router)
    app.include_router(me.router)
    app.include_router(admin.router)
    app.include_router(subscriptions.router)
    app.include_router(episodes.router)
    app.include_router(search.router)
    app.include_router(podcasts.router)

    if config.static_dir is not None:
        app.mount("/", web.SPAStaticFiles(directory=config.static_dir, html=True), name="web")
    return app
