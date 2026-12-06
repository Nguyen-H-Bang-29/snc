"""Impersonation over HTTP (SPEC v0.12 §4 *Impersonation*, story A10).

Fixture tree::

    u1 root
    ├── u2 a
    │   └── u3 b
    └── u5 c
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from snc import passwords
from snc.auth import hash_token
from snc.models import Impersonation, Session, User
from snc.settings import IMPERSONATOR_COOKIE, SESSION_COOKIE
from tests.factories import make_session, make_user

pytestmark = pytest.mark.db

JSON = {"content-type": "application/json"}


@dataclass(frozen=True, slots=True)
class Tree:
    root: User
    a: User
    b: User
    c: User


@pytest.fixture
async def tree(db: AsyncSession) -> Tree:
    root = await make_user(db, "u1")
    a = await make_user(db, "u2", root)
    b = await make_user(db, "u3", a)
    c = await make_user(db, "u5", root)
    return Tree(root=root, a=a, b=b, c=c)


async def _as(api: AsyncClient, db: AsyncSession, user: User) -> str:
    token = await make_session(db, user)
    api.cookies.set(SESSION_COOKIE, token, domain="snc.test")
    return token


async def _impersonate(api: AsyncClient, target: User) -> Response:
    return await api.post(f"/api/users/{target.id}/impersonate", json={})


async def _start(api: AsyncClient, db: AsyncSession, actor: User, target: User) -> str:
    """Sign in as ``actor`` and impersonate ``target``; returns the actor's own token."""
    own = await _as(api, db, actor)
    resp = await _impersonate(api, target)
    assert resp.status_code == 200, resp.text
    return own


async def _imp_rows(db: AsyncSession) -> list[Impersonation]:
    return list((await db.execute(select(Impersonation))).scalars())


# ---------------------------------------------------------------- start
async def test_manager_acts_as_member_with_banner_data(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    own = await _as(api, db, tree.a)
    resp = await _impersonate(api, tree.b)

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["id"] == str(tree.b.id)
    assert body["impersonated_by"] == {
        "id": str(tree.a.id),
        "display_name": tree.a.display_name,
        "active": True,
    }
    assert resp.cookies[IMPERSONATOR_COOKIE] == own
    new_token = resp.cookies[SESSION_COOKIE]
    assert new_token != own
    assert "Max-Age=3600" in next(
        h for h in resp.headers.get_list("set-cookie") if h.startswith(SESSION_COOKIE)
    )

    me = await api.get("/api/me")
    assert me.json()["id"] == str(tree.b.id)
    assert me.json()["impersonated_by"]["id"] == str(tree.a.id)

    (row,) = await _imp_rows(db)
    assert (row.actor_id, row.target_id, row.ended_at) == (tree.a.id, tree.b.id, None)
    session = await db.get(Session, hash_token(new_token))
    assert session is not None
    assert session.impersonation_id == row.id
    assert session.expires_at == row.expires_at
    assert timedelta(minutes=59) < row.expires_at - datetime.now(UTC) <= timedelta(hours=1)


async def test_parked_actor_token_lives_only_as_long_as_the_actor_session(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    own = await _as(api, db, tree.a)
    await db.execute(
        update(Session)
        .where(Session.token_hash == hash_token(own))
        .values(expires_at=datetime.now(UTC) + timedelta(hours=5))
    )
    resp = await _impersonate(api, tree.b)
    header = next(
        h for h in resp.headers.get_list("set-cookie") if h.startswith(IMPERSONATOR_COOKIE)
    )
    max_age = int(header.split("Max-Age=")[1].split(";")[0])
    assert 5 * 3600 - 60 < max_age <= 5 * 3600


async def test_root_can_impersonate_anyone_below(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    await _as(api, db, tree.root)
    assert (await _impersonate(api, tree.b)).status_code == 200


async def test_own_session_is_not_marked(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    await _as(api, db, tree.a)
    assert (await api.get("/api/me")).json()["impersonated_by"] is None


@pytest.mark.parametrize(
    ("caller", "target"),
    [("a", "c"), ("b", "a"), ("a", "root"), ("a", "a"), ("c", "b")],
    ids=["peer", "ancestor", "root", "self", "cousin"],
)
async def test_outside_the_manage_rule_is_403(
    api: AsyncClient, db: AsyncSession, tree: Tree, caller: str, target: str
) -> None:
    await _as(api, db, getattr(tree, caller))
    resp = await _impersonate(api, getattr(tree, target))
    assert (resp.status_code, resp.json()["code"]) == (403, "forbidden")
    assert await _imp_rows(db) == []


async def test_unknown_member_is_404(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    await _as(api, db, tree.a)
    resp = await api.post("/api/users/00000000-0000-4000-8000-000000000000/impersonate", json={})
    assert resp.status_code == 404


async def test_cut_member_cannot_be_impersonated(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    await db.execute(update(User).where(User.id == tree.b.id).values(revoked_at=datetime.now(UTC)))
    await _as(api, db, tree.a)
    resp = await _impersonate(api, tree.b)
    assert (resp.status_code, resp.json()["code"]) == (403, "forbidden")


async def test_needs_a_session(api: AsyncClient, tree: Tree) -> None:
    assert (await _impersonate(api, tree.b)).status_code == 401


# ---------------------------------------------------------------- while impersonating
@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "/api/auth/logout", {}),
        ("PUT", "/api/me/password", {"new_password": "một mật khẩu đủ dài"}),
        ("POST", "/api/users/{c}/password-reset", {}),
        ("POST", "/api/users/{c}/impersonate", {}),
        ("PATCH", "/api/me", {"bank": None}),
        ("DELETE", "/api/me/pay-qr", None),
    ],
    ids=["logout", "setPassword", "createPasswordReset", "nested", "bank", "deletePayQr"],
)
async def test_own_acts_are_refused(
    api: AsyncClient, db: AsyncSession, tree: Tree, method: str, path: str, body: object
) -> None:
    await _start(api, db, tree.root, tree.a)  # as a, who manages b: only impersonation forbids
    resp = await api.request(method, path.format(c=tree.b.id), json=body, headers=JSON)
    assert (resp.status_code, resp.json()["code"]) == (403, "impersonation_forbidden")


async def test_pay_qr_upload_is_refused(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    await _start(api, db, tree.a, tree.b)
    resp = await api.put(
        "/api/me/pay-qr", content=b"\x89PNG\r\n\x1a\n", headers={"content-type": "image/png"}
    )
    assert (resp.status_code, resp.json()["code"]) == (403, "impersonation_forbidden")


async def test_actions_are_the_targets(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    await _start(api, db, tree.a, tree.b)
    resp = await api.patch("/api/me", json={"display_name": "Bê"})
    assert resp.status_code == 200
    assert resp.json()["impersonated_by"]["id"] == str(tree.a.id)
    await db.refresh(tree.b)
    assert tree.b.display_name == "Bê"


async def test_session_does_not_slide(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    await _start(api, db, tree.a, tree.b)
    (row,) = await _imp_rows(db)
    stale = datetime.now(UTC) - timedelta(hours=2)
    await db.execute(
        update(Session).where(Session.impersonation_id == row.id).values(last_seen_at=stale)
    )
    resp = await api.get("/api/me")
    assert resp.status_code == 200
    assert SESSION_COOKIE not in resp.cookies
    session = (
        await db.execute(select(Session).where(Session.impersonation_id == row.id))
    ).scalar_one()
    await db.refresh(session)
    assert session.expires_at == row.expires_at


async def test_cutting_the_actor_ends_it_at_once(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    await _start(api, db, tree.a, tree.b)
    assert (await api.get("/api/me")).status_code == 200
    # Revoke the actor directly: only the actor's activeness changes, the target stays active.
    await db.execute(update(User).where(User.id == tree.a.id).values(revoked_at=datetime.now(UTC)))
    assert (await api.get("/api/me")).status_code == 401


async def test_ended_impersonation_row_invalidates_the_session(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    await _start(api, db, tree.a, tree.b)
    await db.execute(update(Impersonation).values(ended_at=datetime.now(UTC)))
    assert (await api.get("/api/me")).status_code == 401


# ---------------------------------------------------------------- end
async def test_end_restores_the_actor(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    own = await _start(api, db, tree.a, tree.b)
    imp_token = api.cookies.get(SESSION_COOKIE)
    assert imp_token is not None

    resp = await api.post("/api/auth/impersonation/end", json={})

    assert resp.status_code == 200, resp.text
    assert resp.json()["id"] == str(tree.a.id)
    assert resp.json()["impersonated_by"] is None
    assert resp.cookies[SESSION_COOKIE] == own
    assert any(
        h.startswith(f"{IMPERSONATOR_COOKIE}=") and "Max-Age=0" in h
        for h in resp.headers.get_list("set-cookie")
    )
    assert await db.get(Session, hash_token(imp_token)) is None
    (row,) = await _imp_rows(db)
    await db.refresh(row)
    assert row.ended_at is not None
    assert (await api.get("/api/me")).json()["id"] == str(tree.a.id)


async def test_end_works_after_the_hour(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    await _start(api, db, tree.a, tree.b)
    past = datetime.now(UTC) - timedelta(minutes=1)
    await db.execute(
        update(Session).where(Session.impersonation_id.is_not(None)).values(expires_at=past)
    )
    assert (await api.get("/api/me")).status_code == 401
    resp = await api.post("/api/auth/impersonation/end", json={})
    assert resp.status_code == 200
    assert resp.json()["id"] == str(tree.a.id)


async def test_end_without_impersonator_cookie_is_409(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    await _as(api, db, tree.a)
    resp = await api.post("/api/auth/impersonation/end", json={})
    assert (resp.status_code, resp.json()["code"]) == (409, "not_impersonating")


async def test_end_when_actor_session_is_gone_is_401_but_still_ends(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    own = await _start(api, db, tree.a, tree.b)
    await db.execute(
        update(Session)
        .where(Session.token_hash == hash_token(own))
        .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )

    resp = await api.post("/api/auth/impersonation/end", json={})

    assert (resp.status_code, resp.json()["code"]) == (401, "unauthenticated")
    cleared = resp.headers.get_list("set-cookie")
    assert any(h.startswith(f"{SESSION_COOKIE}=") and "Max-Age=0" in h for h in cleared)
    assert any(h.startswith(f"{IMPERSONATOR_COOKIE}=") and "Max-Age=0" in h for h in cleared)
    (row,) = await _imp_rows(db)
    await db.refresh(row)
    assert row.ended_at is not None


async def test_end_does_not_close_someone_elses_impersonation(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    await _start(api, db, tree.a, tree.b)
    # A stale impersonator cookie of root's, with a's impersonation session still current.
    api.cookies.set(IMPERSONATOR_COOKIE, await make_session(db, tree.root), domain="snc.test")
    resp = await api.post("/api/auth/impersonation/end", json={})
    assert (resp.status_code, resp.json()["code"]) == (409, "not_impersonating")
    (row,) = await _imp_rows(db)
    await db.refresh(row)
    assert row.ended_at is None


async def test_stale_actor_token_is_never_restored_over_another_users_session(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    """Shared browser: a impersonated b and left; later c is signed in there."""
    await _start(api, db, tree.a, tree.b)
    c_token = await _as(api, db, tree.c)

    resp = await api.post("/api/auth/impersonation/end", json={})

    assert (resp.status_code, resp.json()["code"]) == (409, "not_impersonating")
    assert SESSION_COOKIE not in resp.cookies
    assert any(
        h.startswith(f"{IMPERSONATOR_COOKIE}=") and "Max-Age=0" in h
        for h in resp.headers.get_list("set-cookie")
    )
    assert api.cookies.get(SESSION_COOKIE) == c_token
    assert (await api.get("/api/me")).json()["id"] == str(tree.c.id)


async def test_sign_in_drops_a_leftover_impersonator_cookie(
    api: AsyncClient, db: AsyncSession, tree: Tree, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(passwords, "PARAMS", passwords.TEST_PARAMS)
    pw = "một mật khẩu đủ dài"
    await db.execute(
        update(User)
        .where(User.id == tree.c.id)
        .values(password_hash=passwords.hash_password(pw), password_set_at=datetime.now(UTC))
    )
    await _start(api, db, tree.a, tree.b)

    resp = await api.post("/api/auth/password/login", json={"email": tree.c.email, "password": pw})

    assert resp.status_code == 200, resp.text
    assert any(
        h.startswith(f"{IMPERSONATOR_COOKIE}=") and "Max-Age=0" in h
        for h in resp.headers.get_list("set-cookie")
    )


async def test_logout_drops_the_impersonator_cookie(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    await _as(api, db, tree.a)
    resp = await api.post("/api/auth/logout", json={})
    assert resp.status_code == 204
    assert any(
        h.startswith(f"{IMPERSONATOR_COOKIE}=") and "Max-Age=0" in h
        for h in resp.headers.get_list("set-cookie")
    )


# ---------------------------------------------------------------- history
async def test_member_sees_who_acted_as_them(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    now = datetime.now(UTC)
    db.add_all(
        [
            Impersonation(
                actor_id=tree.root.id,
                target_id=tree.b.id,
                started_at=now - timedelta(days=31),
                expires_at=now - timedelta(days=31) + timedelta(hours=1),
            ),
            Impersonation(
                actor_id=tree.root.id,
                target_id=tree.b.id,
                started_at=now - timedelta(days=2),
                expires_at=now - timedelta(days=2) + timedelta(hours=1),
                ended_at=now - timedelta(days=2) + timedelta(minutes=5),
            ),
            Impersonation(
                actor_id=tree.a.id,
                target_id=tree.b.id,
                started_at=now - timedelta(hours=1),
                expires_at=now,
            ),
            Impersonation(
                actor_id=tree.root.id,
                target_id=tree.c.id,
                started_at=now - timedelta(hours=1),
                expires_at=now,
            ),
        ]
    )
    await db.flush()
    await _as(api, db, tree.b)

    resp = await api.get("/api/me/impersonations")

    assert resp.status_code == 200
    items = resp.json()
    assert [i["actor"]["id"] for i in items] == [str(tree.a.id), str(tree.root.id)]
    assert items[0]["ended_at"] is None
    assert items[1]["ended_at"] is not None
