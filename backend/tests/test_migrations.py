"""Migration ↔ ORM agreement and DB-enforced invariants."""

from __future__ import annotations

import unicodedata
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Connection, create_engine, make_url, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from snc.models import Base
from tests.conftest import alembic_config

pytestmark = pytest.mark.db


async def test_models_match_migrated_schema(engine: AsyncEngine) -> None:
    def diff(conn: Connection) -> list[object]:
        ctx = MigrationContext.configure(conn, opts={"compare_type": True})
        return list(compare_metadata(ctx, Base.metadata))

    async with engine.connect() as conn:
        assert await conn.run_sync(diff) == []


_R = "00000000-0000-0000-0000-000000000001"
_B = "00000000-0000-0000-0000-00000000000b"
_A = "00000000-0000-0000-0000-00000000000a"


async def _seed_bill(db: AsyncSession) -> None:
    params = {"r": _R, "b": _B}
    for stmt in (
        "INSERT INTO users (id, display_name, email, path) VALUES (:r, 'R', 'r@x.co', 'u1')",
        "INSERT INTO bills (id, title, creditor_id, total_vnd, split)"
        " VALUES (:b, 'B', :r, 1000, 'equal')",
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


async def test_only_root_lacks_parent_and_inviter(db: AsyncSession) -> None:
    await db.execute(
        text("INSERT INTO users (id, display_name, email, path) VALUES (:r, 'R', 'r@x.co', 'u1')"),
        {"r": _R},
    )

    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            await db.execute(
                text(
                    "INSERT INTO users (display_name, email, path, parent_id)"
                    " VALUES ('A', 'a@x.co', 'u1.u2', :r)"
                ),
                {"r": _R},
            )


async def test_invite_placement_is_enumerated(db: AsyncSession) -> None:
    await db.execute(
        text("INSERT INTO users (id, display_name, email, path) VALUES (:r, 'R', 'r@x.co', 'u1')"),
        {"r": _R},
    )

    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            await db.execute(
                text(
                    "INSERT INTO invites (token_hash, inviter_id, placement, expires_at)"
                    " VALUES ('\\x00', :r, 'sibling', now())"
                ),
                {"r": _R},
            )


@pytest.mark.parametrize(
    "key",
    ["pay-qr/../x.png", "pay-qr/abc.png", f"pay-qr/{'a' * 32}.gif", f"other/{'a' * 32}.png"],
)
async def test_pay_qr_key_is_a_media_key(db: AsyncSession, key: str) -> None:
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            await db.execute(
                text(
                    "INSERT INTO users (display_name, email, path, pay_qr_key)"
                    " VALUES ('R', 'r@x.co', 'u1', :key)"
                ),
                {"key": key},
            )


async def test_at_most_one_live_reset_link_per_user(db: AsyncSession) -> None:
    await db.execute(
        text("INSERT INTO users (id, display_name, email, path) VALUES (:r, 'R', 'r@x.co', 'u1')"),
        {"r": _R},
    )
    insert = text(
        "INSERT INTO password_resets (token_hash, user_id, created_by, expires_at)"
        " VALUES (:h, :r, :r, now())"
    )
    await db.execute(insert, {"h": b"\x01", "r": _R})

    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            await db.execute(insert, {"h": b"\x02", "r": _R})


async def test_password_hash_and_set_at_go_together(db: AsyncSession) -> None:
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            await db.execute(
                text(
                    "INSERT INTO users (display_name, email, path, password_hash)"
                    " VALUES ('R', 'r@x.co', 'u1', '$argon2id$x')"
                )
            )


@pytest.fixture
def scratch_db_url(database_url: str) -> Iterator[str]:
    """An empty database in the session container, for migrations that must start below head."""
    admin = create_engine(database_url, isolation_level="AUTOCOMMIT")
    name = "snc_migration_scratch"
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {name}"))
        conn.execute(text(f"CREATE DATABASE {name}"))
    try:
        yield make_url(database_url).set(database=name).render_as_string(hide_password=False)
    finally:
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
        admin.dispose()


def test_0002_backfills_inviter_and_round_trips(scratch_db_url: str) -> None:
    """Sync test: Alembic's env.py runs its own event loop."""
    cfg = alembic_config(scratch_db_url)
    command.upgrade(cfg, "0001")
    eng = create_engine(scratch_db_url)
    try:
        with eng.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users (id, display_name, email, path, inviter_id) VALUES"
                    " (:r, 'R', 'r@x.co', 'u1', NULL), (:a, 'A', 'a@x.co', 'u1.u2', :r)"
                ),
                {"r": _R, "a": _A},
            )

        command.upgrade(cfg, "0002")
        with eng.connect() as conn:
            rows = conn.execute(
                text("SELECT path::text, parent_id, invited_by FROM users ORDER BY path")
            )
            assert [
                (p, str(par) if par else None, str(inv) if inv else None) for p, par, inv in rows
            ] == [
                ("u1", None, None),
                ("u1.u2", _R, _R),
            ]

        command.downgrade(cfg, "0001")
        with eng.connect() as conn:
            inviter = conn.execute(text("SELECT inviter_id FROM users WHERE id = :a"), {"a": _A})
            assert str(inviter.scalar_one()) == _R
    finally:
        eng.dispose()


def test_0003_drops_bill_creator_and_round_trips(scratch_db_url: str) -> None:
    """v0.6: creator = creditor, so created_by goes; downgrade restores it from creditor_id."""
    cfg = alembic_config(scratch_db_url)
    command.upgrade(cfg, "0002")
    eng = create_engine(scratch_db_url)
    try:
        with eng.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users (id, display_name, email, path)"
                    " VALUES (:r, 'R', 'r@x.co', 'u1')"
                ),
                {"r": _R},
            )
            conn.execute(
                text(
                    "INSERT INTO bills (id, title, creditor_id, created_by, total_vnd, split)"
                    " VALUES (:b, 'B', :r, :r, 1000, 'equal')"
                ),
                {"r": _R, "b": _B},
            )

        command.upgrade(cfg, "0003")
        with eng.connect() as conn:
            cols = conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns"
                    " WHERE table_name = 'bills' AND column_name = 'created_by'"
                )
            )
            assert cols.first() is None

        command.downgrade(cfg, "0002")
        with eng.connect() as conn:
            creator = conn.execute(text("SELECT created_by FROM bills WHERE id = :b"), {"b": _B})
            assert str(creator.scalar_one()) == _R
    finally:
        eng.dispose()


def test_0004_drops_deferred_event_fields_and_round_trips(scratch_db_url: str) -> None:
    """v0.7: ends_at, rsvp_cutoff and late_leave go; downgrade restores the columns empty."""
    cfg = alembic_config(scratch_db_url)
    command.upgrade(cfg, "0003")
    eng = create_engine(scratch_db_url)
    columns = text(
        "SELECT table_name || '.' || column_name FROM information_schema.columns"
        " WHERE (table_name, column_name) IN"
        " (('events', 'ends_at'), ('events', 'rsvp_cutoff'), ('rsvps', 'late_leave'))"
        " ORDER BY 1"
    )
    try:
        with eng.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users (id, display_name, email, path)"
                    " VALUES (:r, 'R', 'r@x.co', 'u1')"
                ),
                {"r": _R},
            )
            conn.execute(
                text(
                    "INSERT INTO events (id, host_id, title, activity, starts_at, ends_at,"
                    " location, rsvp_cutoff) VALUES (:e, :r, 'T', 'A', now(), now() + interval"
                    " '2 hours', 'L', now() - interval '1 hour')"
                ),
                {"e": _B, "r": _R},
            )
            conn.execute(
                text(
                    "INSERT INTO rsvps (event_id, user_id, status, late_leave, left_at)"
                    " VALUES (:e, :r, 'left', true, now())"
                ),
                {"e": _B, "r": _R},
            )

        command.upgrade(cfg, "0004")
        with eng.connect() as conn:
            assert conn.execute(columns).all() == []
            assert conn.execute(text("SELECT count(*) FROM rsvps")).scalar_one() == 1

        command.downgrade(cfg, "0003")
        with eng.connect() as conn:
            assert [r[0] for r in conn.execute(columns)] == [
                "events.ends_at",
                "events.rsvp_cutoff",
                "rsvps.late_leave",
            ]
            late = conn.execute(text("SELECT late_leave FROM rsvps")).scalar_one()
            assert late is False
    finally:
        eng.dispose()


def test_0005_marks_existing_emails_verified(scratch_db_url: str) -> None:
    """Pre-v0.9 accounts could only sign in via OTP or Google, so their email is verified."""
    cfg = alembic_config(scratch_db_url)
    command.upgrade(cfg, "0004")
    eng = create_engine(scratch_db_url)
    try:
        with eng.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users (id, display_name, email, path, created_at)"
                    " VALUES (:r, 'R', 'r@x.co', 'u1', '2026-01-02T03:04:05Z')"
                ),
                {"r": _R},
            )

        command.upgrade(cfg, "0005")
        with eng.connect() as conn:
            verified = conn.execute(
                text("SELECT email_verified_at = created_at FROM users WHERE id = :r"), {"r": _R}
            )
            assert verified.scalar_one() is True

        command.downgrade(cfg, "0004")
        with eng.connect() as conn:
            gone = conn.execute(text("SELECT to_regclass('password_resets')")).scalar_one()
            assert gone is None
    finally:
        eng.dispose()


def test_0008_normalises_stored_text_to_nfc(scratch_db_url: str) -> None:
    """Rows written before the API normalised input get NFC; the vi_vn collation exists."""
    cfg = alembic_config(scratch_db_url)
    command.upgrade(cfg, "0007")
    eng = create_engine(scratch_db_url)
    nfd = unicodedata.normalize("NFD", "Đức Hằng")
    try:
        with eng.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users (id, display_name, email, path)"
                    " VALUES (:r, :name, 'r@x.co', 'u1')"
                ),
                {"r": _R, "name": nfd},
            )

        command.upgrade(cfg, "0008")
        with eng.connect() as conn:
            name = conn.execute(text("SELECT display_name FROM users")).scalar_one()
            assert name == unicodedata.normalize("NFC", nfd) != nfd
            order = conn.execute(
                text(
                    "SELECT x FROM (VALUES ('Đức'), ('Hà'), ('Dũng')) v(x) ORDER BY x COLLATE vi_vn"
                )
            ).scalars()
            assert list(order) == ["Dũng", "Đức", "Hà"]

        command.downgrade(cfg, "0007")
    finally:
        eng.dispose()


def test_0011_moves_who_joined_from_the_invite_to_the_user(scratch_db_url: str) -> None:
    """v0.23: invites.redeemed_by becomes users.invite_id; downgrade restores the first joiner."""
    member, invite = "00000000-0000-0000-0000-0000000000b1", "00000000-0000-0000-0000-0000000000c1"
    cfg = alembic_config(scratch_db_url)
    command.upgrade(cfg, "0010")
    eng = create_engine(scratch_db_url)
    try:
        with eng.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users (id, display_name, email, path, parent_id, invited_by)"
                    " VALUES (:r, 'R', 'r@x.co', 'u1', NULL, NULL),"
                    "        (:m, 'M', 'm@x.co', 'u1.u2', :r, :r)"
                ),
                {"r": _R, "m": member},
            )
            conn.execute(
                text(
                    "INSERT INTO invites"
                    " (id, token_hash, inviter_id, expires_at, redeemed_by, redeemed_at)"
                    " VALUES (:i, '\\x01', :r, now(), :m, now())"
                ),
                {"i": invite, "r": _R, "m": member},
            )

        command.upgrade(cfg, "0011")
        with eng.connect() as conn:
            rows = conn.execute(text("SELECT id::text, invite_id::text FROM users ORDER BY path"))
            assert [tuple(r) for r in rows] == [(_R, None), (member, invite)]

        command.downgrade(cfg, "0010")
        with eng.connect() as conn:
            back = conn.execute(
                text("SELECT redeemed_by::text, redeemed_at IS NOT NULL FROM invites")
            ).one()
            assert tuple(back) == (member, True)
    finally:
        eng.dispose()
