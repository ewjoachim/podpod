"""ASGI app factory. Run with: granian --interface asgi --factory podpod.main:create_app"""

import contextlib
import datetime as dt
from collections.abc import AsyncGenerator

import anyio
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import text
from starlette.middleware.sessions import SessionMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from podpod import jobs
from podpod.api import admin, episodes, me, search, subscriptions
from podpod.audio import AudioStore
from podpod.auth import routes as auth_routes
from podpod.db import make_engine, make_sessionmaker
from podpod.net.guard import make_client
from podpod.settings import Settings, get_settings
from podpod.web import SPAStaticFiles

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


class OriginCheckMiddleware:
    """CSRF defence on top of SameSite=Lax: state-changing requests must come from our origin."""

    def __init__(self, app: ASGIApp, allowed_origin: str) -> None:
        self.app = app
        self.allowed_origin = allowed_origin.encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] not in SAFE_METHODS:
            origin = dict(scope["headers"]).get(b"origin")
            if origin != self.allowed_origin:
                response = JSONResponse({"detail": "cross-origin request refused"}, status_code=403)
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        engine = make_engine(settings.database_path)
        app.state.engine = engine
        app.state.sessionmaker = make_sessionmaker(engine)
        # Every outgoing fetch of a user-supplied URL goes through the SSRF guard.
        app.state.http = getattr(app.state, "http", None) or make_client()
        app.state.audio = AudioStore(settings.audio_dir, app.state.sessionmaker, app.state.http)
        try:
            async with anyio.create_task_group() as tg:
                if settings.background_jobs:
                    every = dt.timedelta(minutes=settings.feed_refresh_minutes)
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

    app = FastAPI(title="podpod", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.settings = settings
    app.state.oauth = auth_routes.build_oauth(settings)

    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.secret_key.get_secret_value(),
        session_cookie="podpod_login",
        max_age=600,
        path="/auth",
        same_site="lax",
        https_only=settings.secure_cookies,
    )
    app.add_middleware(OriginCheckMiddleware, allowed_origin=settings.public_url)

    @app.get("/healthz", include_in_schema=False)
    async def healthz(request: Request) -> PlainTextResponse:
        """No auth, no side effects: the app booted and SQLite answers. Drives image rollback."""
        async with request.app.state.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return PlainTextResponse("ok")

    app.include_router(auth_routes.router)
    app.include_router(me.router)
    app.include_router(admin.router)
    app.include_router(subscriptions.router)
    app.include_router(episodes.router)
    app.include_router(search.router)

    if settings.static_dir is not None:
        app.mount("/", SPAStaticFiles(directory=settings.static_dir, html=True), name="web")
    return app
