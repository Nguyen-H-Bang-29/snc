"""Reusable invite links (SPEC v0.23 A1, §4 Invites): any number of people join with one link
until it expires or is revoked; who joined is recorded on the user.

Tree: root R, inviter A (child of R).
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from snc import invites, passwords
from snc.models import Invite, User
from snc.settings import SESSION_COOKIE
from snc.tokens import hash_token, new_token
from tests.factories import make_session, make_user

pytestmark = pytest.mark.db

PW = "bóng chuyền tối thứ năm"
JSON_CT = {"content-type": "application/json"}


@pytest.fixture(autouse=True)
def _fast_hashing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(passwords, "PARAMS", passwords.TEST_PARAMS)


@pytest.fixture
async def inviter(db: AsyncSession) -> User:
    root = await make_user(db, "u1")
    return await make_user(db, "u2", root)


async def _as(api: AsyncClient, db: AsyncSession, user: User) -> AsyncClient:
    api.cookies.set(SESSION_COOKIE, await make_session(db, user), domain="snc.test")
    return api


async def _link(api: AsyncClient, db: AsyncSession, user: User, placement: str = "child") -> str:
    resp = await (await _as(api, db, user)).post("/api/invites", json={"placement": placement})
    assert resp.status_code == 201, resp.text
    api.cookies.clear()
    url: str = resp.json()["url"]
    return urlsplit(url).path.removeprefix("/i/")


async def _join(api: AsyncClient, token: str, email: str) -> Response:
    resp = await api.post(
        "/api/auth/password/signup", json={"email": email, "password": PW, "invite_token": token}
    )
    api.cookies.clear()
    return resp


async def _mine(api: AsyncClient, db: AsyncSession, user: User) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = (await (await _as(api, db, user)).get("/api/invites")).json()
    api.cookies.clear()
    return rows


async def test_two_people_join_with_one_link_and_the_inviter_sees_both(
    api: AsyncClient, db: AsyncSession, inviter: User
) -> None:
    token = await _link(api, db, inviter)

    first = await _join(api, token, "an@example.com")
    second = await _join(api, token, "binh@example.com")
    (row,) = await _mine(api, db, inviter)

    assert (first.status_code, second.status_code) == (201, 201)
    assert row["status"] == "active"
    assert [j["user"]["display_name"] for j in row["joined"]] == ["an", "binh"]
    assert all(j["user"]["active"] for j in row["joined"])
    members = (
        await db.execute(select(User).where(User.invite_id == uuid.UUID(row["id"])))
    ).scalars()
    for user in members:
        assert (user.parent_id, user.invited_by) == (inviter.id, inviter.id)
        assert row["joined"][0]["joined_at"] is not None
    assert "redeemed_by" not in row


async def test_a_new_link_is_active_with_nobody_joined(
    api: AsyncClient, db: AsyncSession, inviter: User
) -> None:
    resp = await (await _as(api, db, inviter)).post("/api/invites", json={})

    assert resp.status_code == 201
    assert (resp.json()["invite"]["status"], resp.json()["invite"]["joined"]) == ("active", [])


async def test_peer_link_places_everyone_under_the_inviters_parent(
    api: AsyncClient, db: AsyncSession, inviter: User
) -> None:
    token = await _link(api, db, inviter, "peer")

    await _join(api, token, "an@example.com")
    await _join(api, token, "binh@example.com")

    parents = (
        await db.execute(select(User.parent_id).where(User.invited_by == inviter.id))
    ).scalars()
    assert list(parents) == [inviter.parent_id] * 2


async def test_revoke_stops_joins_keeps_members_and_is_idempotent(
    api: AsyncClient, db: AsyncSession, inviter: User
) -> None:
    token = await _link(api, db, inviter)
    await _join(api, token, "an@example.com")
    (row,) = await _mine(api, db, inviter)
    owner = await _as(api, db, inviter)

    first = await owner.delete(f"/api/invites/{row['id']}", headers=JSON_CT)
    again = await owner.delete(f"/api/invites/{row['id']}", headers=JSON_CT)
    api.cookies.clear()
    late = await _join(api, token, "binh@example.com")
    lookup = await api.get(f"/api/invites/lookup/{token}")
    (after,) = await _mine(api, db, inviter)

    assert (first.status_code, again.status_code) == (204, 204)
    assert (late.status_code, late.json()["code"]) == (400, "invite_invalid")
    assert (lookup.status_code, lookup.json()["code"]) == (404, "invite_invalid")
    assert after["status"] == "revoked"
    assert [(j["user"]["display_name"], j["user"]["active"]) for j in after["joined"]] == [
        ("an", True)
    ]


async def test_an_expired_link_takes_no_more_joins_and_revoking_it_is_harmless(
    api: AsyncClient, db: AsyncSession, inviter: User
) -> None:
    token = await _link(api, db, inviter)
    await _join(api, token, "an@example.com")
    await db.execute(update(Invite).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))

    late = await _join(api, token, "binh@example.com")
    (row,) = await _mine(api, db, inviter)
    revoke = await (await _as(api, db, inviter)).delete(
        f"/api/invites/{row['id']}", headers=JSON_CT
    )

    assert (late.status_code, late.json()["code"]) == (400, "invite_invalid")
    assert (row["status"], len(row["joined"])) == ("expired", 1)
    assert revoke.status_code == 204


async def test_a_cut_inviter_makes_the_link_dead(
    api: AsyncClient, db: AsyncSession, inviter: User
) -> None:
    token = await _link(api, db, inviter)
    await db.execute(update(User).where(User.id == inviter.id).values(revoked_at=func.now()))

    late = await _join(api, token, "an@example.com")

    assert (late.status_code, late.json()["code"]) == (400, "invite_invalid")


async def test_someone_elses_invite_cannot_be_revoked(
    api: AsyncClient, db: AsyncSession, inviter: User
) -> None:
    await _link(api, db, inviter)
    (row,) = await _mine(api, db, inviter)
    other = await make_user(db, "u9", inviter)

    resp = await (await _as(api, db, other)).delete(f"/api/invites/{row['id']}", headers=JSON_CT)

    assert resp.status_code == 404


async def test_two_joins_at_the_same_moment_do_not_wait_for_each_other(
    engine: AsyncEngine,
) -> None:
    """Two real transactions: the second join finishes while the first is still open (the invite
    row is only share-locked, SPEC v0.23 §4 Invites). Committed rows are removed afterwards."""
    tag, token = uuid.uuid4().hex[:12], new_token()
    root_id, invite_id = uuid.uuid4(), uuid.uuid4()
    async with AsyncSession(engine) as setup, setup.begin():
        setup.add(User(id=root_id, display_name="R", email=f"r-{tag}@example.com", path=f"c{tag}"))
        await setup.flush()
        setup.add(
            Invite(
                id=invite_id,
                token_hash=hash_token(token),
                inviter_id=root_id,
                expires_at=datetime.now(UTC) + timedelta(days=1),
            )
        )
    try:
        async with AsyncSession(engine) as one, AsyncSession(engine) as two:
            await invites.join(one, token, f"a-{tag}@example.com", email_verified=True)
            await asyncio.wait_for(
                invites.join(two, token, f"b-{tag}@example.com", email_verified=True), timeout=5
            )
            await two.commit()
            await one.commit()
        async with AsyncSession(engine) as check:
            joined = await check.scalar(
                select(func.count()).select_from(User).where(User.invite_id == invite_id)
            )
        assert joined == 2
    finally:
        async with AsyncSession(engine) as cleanup, cleanup.begin():
            await cleanup.execute(delete(User).where(User.invited_by == root_id))
            await cleanup.execute(delete(Invite).where(Invite.id == invite_id))
            await cleanup.execute(delete(User).where(User.id == root_id))
