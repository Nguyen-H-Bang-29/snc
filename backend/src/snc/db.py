"""Async engine and per-request session.

Every connection pins ``timezone=UTC`` so ``timestamptz`` values round-trip as UTC-aware
datetimes regardless of the server's default (SPEC §4 *Time*).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def make_engine(url: str) -> AsyncEngine:
    """Create the async engine (psycopg 3 driver)."""
    return create_async_engine(
        url,
        pool_pre_ping=True,
        connect_args={"options": "-c timezone=UTC"},
    )


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Session factory; ``expire_on_commit=False`` so response models can read committed rows."""
    return async_sessionmaker(engine, expire_on_commit=False)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """One transaction per request: commit on success, roll back on any exception."""
    factory: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    async with factory() as session, session.begin():
        yield session


# scope="function": FastAPI otherwise runs yield-dependency teardown (our COMMIT) *after* the
# response is sent, so a failed commit would reach the client as 2xx for a lost write.
# https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/
DbSession = Annotated[AsyncSession, Depends(get_session, scope="function")]
