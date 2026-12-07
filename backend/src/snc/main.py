"""ASGI entrypoint: ``uvicorn snc.main:app`` (or ``create_app`` for tests)."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import FastAPI

from snc import password_auth
from snc.db import make_engine, make_sessionmaker
from snc.errors import install_error_handlers
from snc.mail.deps import build_email_sender
from snc.mail.health import RelayHealth
from snc.media import build_media, local_media_dir
from snc.media_files import MediaFiles
from snc.middleware import RequireJsonForMutations
from snc.ratelimit import SlidingWindow
from snc.reminders import DailyBudget
from snc.routers import bills, events, identity
from snc.settings import API_PREFIX, IP_LIMIT, IP_WINDOW_SECONDS, Settings, get_settings
from snc.spa import SpaFiles


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the app. The engine is created in lifespan, so construction does no I/O."""
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        engine = make_engine(str(cfg.database_url))
        app.state.engine = engine
        app.state.sessionmaker = make_sessionmaker(engine)
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(
        title="SNC API",
        version="0.9.0",
        lifespan=lifespan,
        # Never Starlette's debug mode, even when cfg.debug: it replaces our 500 problem+json
        # with an HTML traceback page, which breaks the contract the SPA parses. Tracebacks
        # still reach the server log.
        debug=False,
        # Docs only in debug; the contract lives in docs/openapi.yaml.
        openapi_url=f"{API_PREFIX}/openapi.json" if cfg.debug else None,
        docs_url=f"{API_PREFIX}/docs" if cfg.debug else None,
        redoc_url=None,
    )
    app.state.settings = cfg
    app.state.email_sender = build_email_sender(cfg)
    app.state.relay_health = RelayHealth()
    app.state.login_failures = password_auth.new_failure_limiter()
    app.state.ip_limiter = SlidingWindow(IP_LIMIT, timedelta(seconds=IP_WINDOW_SECONDS))
    app.state.media = build_media(cfg)
    app.state.reminder_budget = DailyBudget(cfg.reminder_daily_cap)
    install_error_handlers(app)
    app.add_middleware(RequireJsonForMutations, prefix=API_PREFIX)
    for module in (identity, events, bills):
        app.include_router(module.router, prefix=API_PREFIX)
    if cfg.media_backend == "local":  # dev: the local store, same-origin (SPEC §7)
        app.mount("/media", MediaFiles(directory=local_media_dir(cfg)), name="media")
    if cfg.spa_dir is not None:  # mounted last: API routes always win
        app.mount("/", SpaFiles(cfg.spa_dir, API_PREFIX), name="spa")
    return app


def __getattr__(name: str) -> FastAPI:
    """Lazy ``snc.main:app`` so tests can import this module without SNC_DATABASE_URL set."""
    if name == "app":
        return create_app()
    raise AttributeError(name)
