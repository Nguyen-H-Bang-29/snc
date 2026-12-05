"""Session resolution + invite-tree activeness (SPEC §4) against a real Postgres."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from snc.auth import current_principal, hash_token, new_token, require_root
from snc.errors import ApiError
from snc.models import Session, User

pytestmark = pytest.mark.db


async def _user(db: AsyncSession, label: str, parent: User | None = None) -> User:
    user = User(
        display_name=label,
        email=f"{label}@example.com",
        path=f"{parent.path}.{label}" if parent else label,
        inviter_id=parent.id if parent else None,
    )
    db.add(user)
    await db.flush()
    return user


async def _login(db: AsyncSession, user: User, *, ttl: timedelta = timedelta(days=30)) -> str:
    token = new_token()
    now = datetime.now(UTC)
    db.add(Session(token_hash=hash_token(token), user_id=user.id, expires_at=now + ttl))
    await db.flush()
    return token


@pytest.fixture
async def tree(db: AsyncSession) -> dict[str, User]:
    """root → a → b, root → c."""
    root = await _user(db, "u1")
    a = await _user(db, "u2", root)
    b = await _user(db, "u3", a)
    c = await _user(db, "u4", root)
    return {"root": root, "a": a, "b": b, "c": c}


async def test_valid_session_resolves_principal(db: AsyncSession, tree: dict[str, User]) -> None:
    token = await _login(db, tree["a"])

    principal = await current_principal(db, Response(), token)

    assert principal.user_id == tree["a"].id
    assert principal.is_root is False
    assert principal.path == "u1.u2"


async def test_root_is_flagged(db: AsyncSession, tree: dict[str, User]) -> None:
    token = await _login(db, tree["root"])

    principal = await current_principal(db, Response(), token)

    assert principal.is_root
    assert await require_root(principal) is principal


async def test_non_root_is_forbidden_from_root_routes(
    db: AsyncSession, tree: dict[str, User]
) -> None:
    principal = await current_principal(db, Response(), await _login(db, tree["c"]))

    with pytest.raises(ApiError) as exc:
        await require_root(principal)
    assert exc.value.status == 403


@pytest.mark.parametrize("token", [None, ""])
async def test_missing_token_is_401(db: AsyncSession, token: str | None) -> None:
    with pytest.raises(ApiError) as exc:
        await current_principal(db, Response(), token)
    assert exc.value.code == "unauthenticated"


async def test_expired_session_is_401(db: AsyncSession, tree: dict[str, User]) -> None:
    token = await _login(db, tree["a"], ttl=timedelta(seconds=-1))

    with pytest.raises(ApiError):
        await current_principal(db, Response(), token)


async def test_cutting_an_ancestor_revokes_the_whole_branch(
    db: AsyncSession, tree: dict[str, User]
) -> None:
    token_b = await _login(db, tree["b"])
    token_c = await _login(db, tree["c"])

    tree["a"].revoked_at = datetime.now(UTC)  # cut a ⇒ a and b inactive
    await db.flush()

    with pytest.raises(ApiError):
        await current_principal(db, Response(), token_b)
    assert (await current_principal(db, Response(), token_c)).user_id == tree["c"].id


async def test_uncut_restores_access(db: AsyncSession, tree: dict[str, User]) -> None:
    token_b = await _login(db, tree["b"])
    tree["a"].revoked_at = datetime.now(UTC)
    await db.flush()
    tree["a"].revoked_at = None
    await db.flush()

    assert (await current_principal(db, Response(), token_b)).user_id == tree["b"].id


async def test_stale_session_slides_expiry_and_cookie(
    db: AsyncSession, tree: dict[str, User]
) -> None:
    token = await _login(db, tree["a"], ttl=timedelta(days=1))
    stale = datetime.now(UTC) - timedelta(hours=2)
    row = (
        await db.execute(select(Session).where(Session.token_hash == hash_token(token)))
    ).scalar_one()
    row.last_seen_at = stale
    await db.flush()
    response = Response()

    await current_principal(db, response, token)

    await db.refresh(row)
    assert row.expires_at > datetime.now(UTC) + timedelta(days=29)
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("__Host-snc_session=")
    for attr in ("HttpOnly", "Secure", "SameSite=lax", "Path=/", "Max-Age=2592000"):
        assert attr in cookie


async def test_fresh_session_is_not_rewritten(db: AsyncSession, tree: dict[str, User]) -> None:
    response = Response()

    await current_principal(db, response, await _login(db, tree["a"]))

    assert "set-cookie" not in response.headers
