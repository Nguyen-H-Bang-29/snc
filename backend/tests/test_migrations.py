"""Migration ↔ ORM agreement and DB-enforced invariants."""

from __future__ import annotations

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from snc.models import Base

pytestmark = pytest.mark.db


async def test_models_match_migrated_schema(engine: AsyncEngine) -> None:
    def diff(conn: Connection) -> list[object]:
        ctx = MigrationContext.configure(conn, opts={"compare_type": True})
        return list(compare_metadata(ctx, Base.metadata))

    async with engine.connect() as conn:
        assert await conn.run_sync(diff) == []


_R = "00000000-0000-0000-0000-000000000001"
_B = "00000000-0000-0000-0000-00000000000b"


async def _seed_bill(db: AsyncSession) -> None:
    params = {"r": _R, "b": _B}
    for stmt in (
        "INSERT INTO users (id, display_name, email, path) VALUES (:r, 'R', 'r@x.co', 'u1')",
        "INSERT INTO bills (id, title, creditor_id, created_by, total_vnd, split)"
        " VALUES (:b, 'B', :r, :r, 1000, 'equal')",
        "INSERT INTO bill_log (bill_id, actor_id, kind) VALUES (:b, :r, 'created')",
    ):
        await db.execute(text(stmt), params)


@pytest.mark.parametrize(
    "stmt",
    ["UPDATE bill_log SET kind = 'voided'", "DELETE FROM bill_log", "TRUNCATE bill_log CASCADE"],
)
async def test_bill_log_is_append_only(db: AsyncSession, stmt: str) -> None:
    await _seed_bill(db)

    with pytest.raises(DBAPIError, match="append-only"):
        async with db.begin_nested():
            await db.execute(text(stmt))


async def test_email_is_case_insensitive_unique(db: AsyncSession) -> None:
    await db.execute(
        text("INSERT INTO users (display_name, email, path) VALUES ('A', 'Ann@X.co', 'u1')")
    )

    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            await db.execute(
                text("INSERT INTO users (display_name, email, path) VALUES ('B', 'ann@x.co', 'u2')")
            )


async def test_bank_fields_all_or_none(db: AsyncSession) -> None:
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            await db.execute(
                text(
                    "INSERT INTO users (display_name, email, path, bank_bin)"
                    " VALUES ('A', 'a@x.co', 'u1', '970436')"
                )
            )
