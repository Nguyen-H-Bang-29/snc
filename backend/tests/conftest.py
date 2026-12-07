"""Shared fixtures: one Postgres 16 container per test session, migrated with Alembic.

Each DB test runs inside an outer transaction that is rolled back, so tests are isolated
without re-creating the schema (SQLAlchemy "join an external transaction" recipe:
https://docs.sqlalchemy.org/en/20/orm/session_transaction.html#joining-a-session-into-an-external-transaction-such-as-for-test-suites).
"""

from __future__ import annotations

import tempfile
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Final

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from testcontainers.community.postgres import PostgresContainer

from snc.db import get_session, make_engine
from snc.main import create_app
from snc.media import memory_media
from snc.ratelimit import SlidingWindow
from snc.reminders import DailyBudget
from snc.settings import Settings
from tests.fakes import RecordingPurger

BACKEND_DIR: Final = Path(__file__).resolve().parents[1]
REPO_ROOT: Final = BACKEND_DIR.parent


def alembic_config(url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    cfg.attributes["skip_logging"] = True
    return cfg


def make_settings(database_url: str, **overrides: object) -> Settings:
    """Settings for tests. The SMTP target is never contacted: endpoint tests override
    ``get_email_sender`` with tests.fakes.MemoryEmailSender."""
    values: dict[str, object] = {
        "database_url": database_url,
        "smtp_url": "smtp://127.0.0.1:2525",
        "mail_from": "SNC <no-reply@snc.test>",
        # Never the repo's var/media; endpoint tests swap in an in-memory store anyway.
        "media_backend": "local",
        "media_dir": Path(tempfile.mkdtemp(prefix="snc-media-")),
    }
    return Settings.model_validate(values | overrides)


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    with PostgresContainer("postgres:16-alpine", driver="psycopg") as pg:
        url = pg.get_connection_url()
        command.upgrade(alembic_config(url), "head")
        yield url


@pytest.fixture(scope="session")
async def engine(database_url: str) -> AsyncIterator[AsyncEngine]:
    eng = make_engine(database_url)
    yield eng
    await eng.dispose()


@pytest.fixture
async def db(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Session whose work is rolled back after the test (savepoints for inner commits)."""
    async with engine.connect() as conn:
        outer = await conn.begin()
        session = AsyncSession(
            bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )
        try:
            yield session
        finally:
            await session.close()
            await outer.rollback()


@pytest.fixture(scope="session")
def app(database_url: str) -> FastAPI:
    return create_app(make_settings(database_url))


def _fresh_limits(app: FastAPI) -> None:
    """The app lives for the whole session; give each test its own per-IP budget and an empty
    in-memory media store (never the local directory or a real bucket)."""
    old: SlidingWindow = app.state.ip_limiter
    app.state.ip_limiter = SlidingWindow(old.limit, old.window)
    app.state.media = memory_media(purger=RecordingPurger())
    budget: DailyBudget = app.state.reminder_budget
    app.state.reminder_budget = DailyBudget(budget.cap)


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    """HTTPS base URL so the Secure ``__Host-`` cookie is sent back."""
    _fresh_limits(app)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="https://snc.test") as c,
    ):
        yield c


@pytest.fixture
async def api(app: FastAPI, db: AsyncSession) -> AsyncIterator[AsyncClient]:
    """Client whose requests run inside the test's rolled-back ``db`` transaction, so endpoint
    tests can seed rows with tests.factories and observe the handler's writes."""

    async def _same_session() -> AsyncIterator[AsyncSession]:
        yield db

    _fresh_limits(app)
    app.dependency_overrides[get_session] = _same_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="https://snc.test") as c:
            yield c
    finally:
        app.dependency_overrides.pop(get_session, None)
