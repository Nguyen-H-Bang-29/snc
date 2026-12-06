"""Manager-issued password reset links over HTTP (SPEC v0.9 §4 *Reset links*, A9).

Fixture tree::

    u1 root
    ├── u2 a
    │   └── u3 b
    └── u5 c
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from snc import passwords
from snc.auth import hash_token
from snc.models import PasswordReset, Session, User
from snc.settings import SESSION_COOKIE
from tests.factories import make_session, make_user

pytestmark = pytest.mark.db

NEW_PW = "bóng chuyền tối thứ năm"


@pytest.fixture(autouse=True)
def _cheap_hashing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Production parameters cost ~64 MiB and ~100 ms per hash; not needed for flow tests."""
    monkeypatch.setattr(passwords, "PARAMS", passwords.TEST_PARAMS)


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


async def _as(api: AsyncClient, db: AsyncSession, user: User) -> AsyncClient:
    api.cookies.set(SESSION_COOKIE, await make_session(db, user), domain="snc.test")
    return api


async def _create(api: AsyncClient, db: AsyncSession, caller: User, target: User) -> str:
    resp = await (await _as(api, db, caller)).post(
        f"/api/users/{target.id}/password-reset", json={}
    )
    assert resp.status_code == 201, resp.text
    api.cookies.clear()
    url: str = resp.json()["url"]
    return urlsplit(url).path.removeprefix("/r/")


# ---------------------------------------------------------------- create
async def test_manager_creates_24h_link_storing_only_the_hash(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    resp = await (await _as(api, db, tree.a)).post(
        f"/api/users/{tree.b.id}/password-reset", json={}
    )

    assert resp.status_code == 201, resp.text
    body = resp.json()
    raw_url: str = body["url"]
    url = urlsplit(raw_url)
    assert url.path.startswith("/r/")
    token = url.path.removeprefix("/r/")
    expires = datetime.fromisoformat(body["expires_at"])
    assert abs(expires - (datetime.now(UTC) + timedelta(hours=24))) < timedelta(minutes=1)
    row = await db.get(PasswordReset, hash_token(token))
    assert row is not None
    assert (row.user_id, row.created_by) == (tree.b.id, tree.a.id)


@pytest.mark.parametrize(
    ("caller", "target", "status"),
    [
        ("b", "a", 403),  # ancestor
        ("a", "c", 403),  # peer branch
        ("a", "a", 403),  # self
        ("root", "root", 403),  # root recovers via Google/OTP, not a link
        ("root", "b", 201),  # root manages everyone else
    ],
)
async def test_manage_rule(
    api: AsyncClient, db: AsyncSession, tree: Tree, caller: str, target: str, status: int
) -> None:
    resp = await (await _as(api, db, getattr(tree, caller))).post(
        f"/api/users/{getattr(tree, target).id}/password-reset", json={}
    )

    assert resp.status_code == status, resp.text
    if status == 403:
        assert resp.json()["code"] == "forbidden"


async def test_unknown_user_is_404(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    resp = await (await _as(api, db, tree.root)).post(
        "/api/users/00000000-0000-0000-0000-0000000000ff/password-reset", json={}
    )

    assert resp.status_code == 404


async def test_new_link_replaces_unused_one(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    old = await _create(api, db, tree.a, tree.b)
    new = await _create(api, db, tree.root, tree.b)

    assert (await api.get(f"/api/auth/password-reset/{old}")).json()["code"] == "reset_invalid"
    assert (await api.get(f"/api/auth/password-reset/{new}")).status_code == 200


# ---------------------------------------------------------------- lookup
async def test_lookup_is_public_and_names_both_people(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    token = await _create(api, db, tree.a, tree.b)

    resp = await api.get(f"/api/auth/password-reset/{token}")

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["display_name"], body["created_by"]) == ("U3", "U2")
    assert resp.headers["cache-control"] == "no-store"
    assert resp.headers["referrer-policy"] == "no-referrer"


async def test_lookup_rejects_unknown_expired_and_cut(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    expired = await _create(api, db, tree.a, tree.b)
    await db.execute(
        update(PasswordReset)
        .where(PasswordReset.token_hash == hash_token(expired))
        .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )
    cut = await _create(api, db, tree.root, tree.c)
    await db.execute(update(User).where(User.id == tree.c.id).values(revoked_at=func.now()))

    for token in ("nope", expired, cut):
        resp = await api.get(f"/api/auth/password-reset/{token}")
        assert resp.status_code == 400, token
        assert resp.json()["code"] == "reset_invalid"


async def test_link_dies_when_an_ancestor_is_cut(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    token = await _create(api, db, tree.root, tree.b)
    await db.execute(update(User).where(User.id == tree.a.id).values(revoked_at=func.now()))

    assert (await api.get(f"/api/auth/password-reset/{token}")).status_code == 400


# ---------------------------------------------------------------- redeem
async def test_redeem_sets_password_ends_other_sessions_and_signs_in(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    await make_session(db, tree.b)  # e.g. a forgotten phone
    token = await _create(api, db, tree.a, tree.b)

    resp = await api.post("/api/auth/password-reset", json={"token": token, "new_password": NEW_PW})

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["is_new"] is False
    assert body["me"]["id"] == str(tree.b.id)
    assert body["me"]["has_password"] is True
    cookie = resp.cookies.get(SESSION_COOKIE)
    assert cookie
    sessions = (await db.scalars(select(Session).where(Session.user_id == tree.b.id))).all()
    assert [s.token_hash for s in sessions] == [hash_token(cookie)]
    await db.refresh(tree.b)
    assert passwords.verify_password(tree.b.password_hash, NEW_PW)
    assert tree.b.password_set_at is not None
    me = await api.get("/api/me")
    assert me.status_code == 200, me.text


async def test_link_is_single_use(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    token = await _create(api, db, tree.a, tree.b)
    first = await api.post(
        "/api/auth/password-reset", json={"token": token, "new_password": NEW_PW}
    )
    assert first.status_code == 200

    again = await api.post(
        "/api/auth/password-reset", json={"token": token, "new_password": NEW_PW + "!"}
    )

    assert again.status_code == 400
    assert again.json()["code"] == "reset_invalid"


async def test_weak_password_is_422_and_keeps_the_link(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    token = await _create(api, db, tree.a, tree.b)

    resp = await api.post(
        "/api/auth/password-reset", json={"token": token, "new_password": "password1"}
    )

    assert resp.status_code == 422
    assert (await api.get(f"/api/auth/password-reset/{token}")).status_code == 200


# ---------------------------------------------------------------- me
async def test_me_reports_password_and_email_verification(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    resp = await (await _as(api, db, tree.b)).get("/api/me")

    assert resp.status_code == 200, resp.text
    me = resp.json()
    assert me["has_password"] is False
    assert me["email_verified"] is False  # factory users have no verified email
    assert me["is_root"] is False
    assert me["has_pay_qr"] is False
    assert me["bank"] is None
