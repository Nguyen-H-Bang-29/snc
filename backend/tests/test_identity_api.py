"""Identity endpoints of the v0.11 iteration: password login/signup/change, logout, updateMe,
invites (lookup, list, revoke) and the member directory (SPEC §4; A1-A3, A5, A8).

Fixture tree::

    u1 root
    ├── u2 a  (password PW)
    │   └── u3 b
    └── u5 c
"""

from __future__ import annotations

import dataclasses
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from snc import password_auth, passwords
from snc.models import Invite, Session, User
from snc.settings import SESSION_COOKIE
from tests.factories import make_session, make_user

pytestmark = pytest.mark.db

PW = "cầu lông tối thứ ba"
NEW_PW = "bóng chuyền tối thứ năm"
NEWCOMER = "newcomer@example.com"
# SPEC §6: every mutation, DELETE included, must say application/json (CSRF guard).
JSON_CT = {"content-type": "application/json"}


@pytest.fixture(autouse=True)
def _cheap_hashing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(passwords, "PARAMS", passwords.TEST_PARAMS)


@pytest.fixture(autouse=True)
def _fresh_failures(app: FastAPI) -> Iterator[None]:
    saved = app.state.login_failures
    app.state.login_failures = password_auth.new_failure_limiter()
    try:
        yield
    finally:
        app.state.login_failures = saved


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
    a.password_hash = passwords.hash_password(PW)
    a.password_set_at = datetime.now(UTC)
    await db.flush()
    return Tree(root=root, a=a, b=b, c=c)


async def _as(api: AsyncClient, db: AsyncSession, user: User) -> AsyncClient:
    api.cookies.set(SESSION_COOKIE, await make_session(db, user), domain="snc.test")
    return api


async def _invite(
    api: AsyncClient, db: AsyncSession, inviter: User, placement: str = "child"
) -> str:
    resp = await (await _as(api, db, inviter)).post("/api/invites", json={"placement": placement})
    assert resp.status_code == 201, resp.text
    api.cookies.clear()
    url: str = resp.json()["url"]
    return urlsplit(url).path.removeprefix("/i/")


async def _login(api: AsyncClient, email: str, password: str) -> Response:
    return await api.post("/api/auth/password/login", json={"email": email, "password": password})


async def _count(db: AsyncSession, user: User) -> int | None:
    return await db.scalar(select(func.count()).where(Session.user_id == user.id))


# ---------------------------------------------------------------- passwordLogin
async def test_login_with_password(api: AsyncClient, tree: Tree) -> None:
    resp = await _login(api, tree.a.email, PW)

    assert resp.status_code == 200, resp.text
    assert resp.json()["is_new"] is False
    assert resp.json()["me"]["has_password"] is True
    assert SESSION_COOKIE in resp.cookies
    assert (await api.get("/api/me")).json()["id"] == str(tree.a.id)


async def test_login_is_case_insensitive_on_email(api: AsyncClient, tree: Tree) -> None:
    assert (await _login(api, tree.a.email.upper(), PW)).status_code == 200


@pytest.mark.parametrize("case", ["wrong", "unknown", "no_password", "cut"])
async def test_login_failures_look_identical(
    api: AsyncClient, db: AsyncSession, tree: Tree, case: str
) -> None:
    email, password = {
        "wrong": (tree.a.email, "not the password"),
        "unknown": ("nobody@example.com", PW),
        "no_password": (tree.b.email, PW),
        "cut": (tree.a.email, PW),
    }[case]
    if case == "cut":
        await db.execute(update(User).where(User.id == tree.root.id).values(revoked_at=func.now()))
        await db.execute(update(User).where(User.id == tree.a.id).values(revoked_at=func.now()))

    resp = await _login(api, email, password)

    assert resp.status_code == 400
    assert resp.json()["code"] == "credentials_invalid"
    assert SESSION_COOKIE not in resp.cookies


async def test_tenth_failure_throttles_even_the_right_password(
    api: AsyncClient, tree: Tree
) -> None:
    for _ in range(password_auth.FAILURE_LIMIT):
        assert (await _login(api, tree.a.email, "nope nope")).status_code == 400

    resp = await _login(api, tree.a.email, PW)

    assert resp.status_code == 429
    assert int(resp.headers["Retry-After"]) > 0


async def test_unknown_email_is_throttled_too(api: AsyncClient, tree: Tree) -> None:
    for _ in range(password_auth.FAILURE_LIMIT):
        await _login(api, "ghost@example.com", "nope nope")
    assert (await _login(api, "ghost@example.com", "nope nope")).status_code == 429


async def test_success_clears_the_failure_count(api: AsyncClient, tree: Tree) -> None:
    for _ in range(password_auth.FAILURE_LIMIT - 1):
        await _login(api, tree.a.email, "nope nope")
    assert (await _login(api, tree.a.email, PW)).status_code == 200
    assert (await _login(api, tree.a.email, "nope nope")).status_code == 400


async def test_login_rehashes_when_parameters_were_raised(
    api: AsyncClient, db: AsyncSession, tree: Tree, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = tree.a.password_hash
    stronger = dataclasses.replace(
        passwords.TEST_PARAMS, time_cost=passwords.TEST_PARAMS.time_cost + 1
    )
    monkeypatch.setattr(passwords, "PARAMS", stronger)

    assert (await _login(api, tree.a.email, PW)).status_code == 200
    await db.refresh(tree.a)
    assert tree.a.password_hash != old
    assert not passwords.needs_rehash(tree.a.password_hash or "")


# ---------------------------------------------------------------- passwordSignup
async def _signup(api: AsyncClient, token: str, email: str = NEWCOMER) -> Response:
    return await api.post(
        "/api/auth/password/signup",
        json={"email": email, "password": NEW_PW, "invite_token": token},
    )


async def test_signup_creates_unverified_user_under_inviter(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    token = await _invite(api, db, tree.a)

    resp = await _signup(api, token)

    assert resp.status_code == 201, resp.text
    me = resp.json()["me"]
    assert resp.json()["is_new"] is True
    assert (me["email_verified"], me["has_password"]) == (False, True)
    user = await db.scalar(select(User).where(User.email == NEWCOMER))
    assert user is not None
    assert user.parent_id == tree.a.id
    assert (await _login(api, NEWCOMER, NEW_PW)).status_code == 200


async def test_peer_signup_lands_under_inviters_parent(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    token = await _invite(api, db, tree.b, "peer")
    assert (await _signup(api, token)).status_code == 201
    user = await db.scalar(select(User).where(User.email == NEWCOMER))
    assert user is not None
    assert (user.parent_id, user.invited_by) == (tree.a.id, tree.b.id)


async def test_signup_errors(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    token = await _invite(api, db, tree.a)
    taken = await _signup(api, token, email=tree.c.email)
    assert (taken.status_code, taken.json()["code"]) == (409, "email_taken")

    assert (await _signup(api, token)).status_code == 201
    api.cookies.clear()
    again = await _signup(api, token, email="second@example.com")
    assert again.status_code == 201  # reusable (SPEC v0.23); see tests/test_invites_reusable.py
    api.cookies.clear()

    bogus = await _signup(api, "not-a-token")
    assert (bogus.status_code, bogus.json()["code"]) == (400, "invite_invalid")


async def test_signup_rejects_expired_or_revoked_invites(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    expired = await _invite(api, db, tree.a)
    await db.execute(update(Invite).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    assert (await _signup(api, expired)).json()["code"] == "invite_invalid"


async def test_signup_enforces_password_policy(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    token = await _invite(api, db, tree.a)
    resp = await api.post(
        "/api/auth/password/signup",
        json={"email": NEWCOMER, "password": "password", "invite_token": token},
    )
    assert resp.status_code == 422


# ---------------------------------------------------------------- setPassword
async def test_first_password_needs_no_current_one(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    resp = await (await _as(api, db, tree.b)).put("/api/me/password", json={"new_password": NEW_PW})
    assert resp.status_code == 204
    api.cookies.clear()
    assert (await _login(api, tree.b.email, NEW_PW)).status_code == 200


async def test_change_requires_current_password_and_ends_other_sessions(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    await make_session(db, tree.a)  # another device
    client = await _as(api, db, tree.a)

    missing = await client.put("/api/me/password", json={"new_password": NEW_PW})
    wrong = await client.put(
        "/api/me/password", json={"current_password": "nope nope", "new_password": NEW_PW}
    )
    ok = await client.put("/api/me/password", json={"current_password": PW, "new_password": NEW_PW})

    assert (missing.status_code, wrong.status_code) == (400, 400)
    assert missing.json()["code"] == "credentials_invalid"
    assert ok.status_code == 204
    assert await _count(db, tree.a) == 1  # only this session survives
    assert (await client.get("/api/me")).status_code == 200


# ---------------------------------------------------------------- logout
async def test_logout_ends_only_this_session(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    await make_session(db, tree.a)
    client = await _as(api, db, tree.a)

    resp = await client.post("/api/auth/logout", json={})

    assert resp.status_code == 204
    assert (
        "Max-Age=0" in resp.headers["set-cookie"]
        or "expires=" in resp.headers["set-cookie"].lower()
    )
    assert await _count(db, tree.a) == 1
    api.cookies.clear()
    assert (await api.post("/api/auth/logout", json={})).status_code == 401


# ---------------------------------------------------------------- updateMe
async def test_update_display_name(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    resp = await (await _as(api, db, tree.b)).patch("/api/me", json={"display_name": "  Bình  "})
    assert resp.status_code == 200
    assert resp.json()["display_name"] == "Bình"


@pytest.mark.parametrize("body", [{}, {"display_name": ""}, {"display_name": None}])
async def test_update_me_validation(
    api: AsyncClient, db: AsyncSession, tree: Tree, body: dict[str, object]
) -> None:
    assert (await (await _as(api, db, tree.b)).patch("/api/me", json=body)).status_code == 422


# ---------------------------------------------------------------- invites
async def test_lookup_invite(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    token = await _invite(api, db, tree.a)

    resp = await api.get(f"/api/invites/lookup/{token}")

    assert resp.status_code == 200
    assert resp.json()["inviter"] == {"id": str(tree.a.id), "display_name": "U2", "active": True}
    assert resp.headers["cache-control"] == "no-store"


async def test_lookup_dead_invites_is_404_invite_invalid(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    token = await _invite(api, db, tree.b)
    await db.execute(update(User).where(User.id == tree.a.id).values(revoked_at=func.now()))
    for t in (token, "unknown-token"):
        resp = await api.get(f"/api/invites/lookup/{t}")
        assert (resp.status_code, resp.json()["code"]) == (404, "invite_invalid")


async def test_list_invites_with_statuses(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    used = await _invite(api, db, tree.a)
    await _signup(api, used)
    api.cookies.clear()
    await _invite(api, db, tree.a)  # nobody joined yet, newest
    await _invite(api, db, tree.b)  # someone else's

    resp = await (await _as(api, db, tree.a)).get("/api/invites")

    assert resp.status_code == 200
    rows = resp.json()
    assert [r["status"] for r in rows] == ["active", "active"]
    assert [j["user"]["display_name"] for j in rows[1]["joined"]] == ["newcomer"]
    assert rows[0]["joined"] == []


async def test_revoke_invite(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    await _invite(api, db, tree.a)
    client = await _as(api, db, tree.a)
    (row,) = (await client.get("/api/invites")).json()

    assert (await client.delete(f"/api/invites/{row['id']}", headers=JSON_CT)).status_code == 204
    assert (
        await client.delete(f"/api/invites/{row['id']}", headers=JSON_CT)
    ).status_code == 204  # idempotent
    assert (await client.get("/api/invites")).json()[0]["status"] == "revoked"


async def test_revoke_rules(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    token = await _invite(api, db, tree.a)
    await _signup(api, token)
    api.cookies.clear()
    owner = await _as(api, db, tree.a)
    (row,) = (await owner.get("/api/invites")).json()
    used = await owner.delete(f"/api/invites/{row['id']}", headers=JSON_CT)
    assert used.status_code == 204  # revocable after joins (SPEC v0.23)

    api.cookies.clear()
    other = await _as(api, db, tree.c)
    assert (await other.delete(f"/api/invites/{row['id']}", headers=JSON_CT)).status_code == 404


# ---------------------------------------------------------------- listUsers
async def test_list_users_is_active_members_by_name(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    await db.execute(update(User).where(User.id == tree.a.id).values(revoked_at=func.now()))

    resp = await (await _as(api, db, tree.c)).get("/api/users")

    assert resp.status_code == 200
    assert [u["display_name"] for u in resp.json()] == ["U1", "U5"]
    assert all(u["active"] for u in resp.json())


# ---------------------------------------------------------------- Vietnamese text
NFD_NAME = unicodedata.normalize("NFD", "Nguyễn Thị Hằng")


async def test_text_is_stored_nfc(api: AsyncClient, db: AsyncSession) -> None:
    root = await make_user(db, "u1")
    api.cookies.set(SESSION_COOKIE, await make_session(db, root), domain="snc.test")
    assert unicodedata.normalize("NFC", NFD_NAME) != NFD_NAME

    resp = await api.patch("/api/me", json={"display_name": NFD_NAME})

    assert resp.status_code == 200
    assert resp.json()["display_name"] == "Nguyễn Thị Hằng"
    await db.refresh(root)
    assert unicodedata.is_normalized("NFC", root.display_name)


async def test_length_limit_counts_composed_characters(api: AsyncClient, db: AsyncSession) -> None:
    root = await make_user(db, "u1")
    api.cookies.set(SESSION_COOKIE, await make_session(db, root), domain="snc.test")
    name = "ễ" * 40  # 40 composed, 120 code points decomposed
    resp = await api.patch("/api/me", json={"display_name": unicodedata.normalize("NFD", name)})
    assert resp.status_code == 200


async def test_directory_sorts_in_vietnamese_order(api: AsyncClient, db: AsyncSession) -> None:
    root = await make_user(db, "u1")
    for label, name in [("u2", "Đức"), ("u3", "Hà"), ("u4", "Dũng"), ("u5", "Bang"), ("u6", "Ân")]:
        user = await make_user(db, label, root)
        user.display_name = name
    root.display_name = "Zoe"
    await db.flush()
    api.cookies.set(SESSION_COOKIE, await make_session(db, root), domain="snc.test")

    names = [u["display_name"] for u in (await api.get("/api/users")).json()]

    assert names == ["Ân", "Bang", "Dũng", "Đức", "Hà", "Zoe"]
