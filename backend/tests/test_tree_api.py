"""Invite tree over HTTP (SPEC v0.4 §4: visibility, manage rule, placement).

Fixture tree (labels are ltree labels)::

    u1 root
    ├── u2 a          (child of root)
    │   └── u3 b      (child of a)
    ├── u4 p          (peer of a: parent root, invited_by a)
    └── u5 c          (child of root)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from snc.auth import hash_token
from snc.models import Invite, Session, User
from snc.settings import INVITE_TTL_SECONDS, SESSION_COOKIE
from tests.factories import make_session, make_user

pytestmark = pytest.mark.db


@dataclass(frozen=True, slots=True)
class Tree:
    root: User
    a: User
    b: User
    p: User
    c: User


@pytest.fixture
async def tree(db: AsyncSession) -> Tree:
    root = await make_user(db, "u1")
    a = await make_user(db, "u2", root)
    b = await make_user(db, "u3", a)
    p = await make_user(db, "u4", root, invited_by=a)
    c = await make_user(db, "u5", root)
    return Tree(root=root, a=a, b=b, p=p, c=c)


async def _as(api: AsyncClient, db: AsyncSession, user: User) -> AsyncClient:
    api.cookies.set(SESSION_COOKIE, await make_session(db, user), domain="snc.test")
    return api


def _nodes(resp: Response) -> dict[str, dict[str, Any]]:
    assert resp.status_code == 200, resp.text
    return {n["display_name"]: n for n in resp.json()}


# ---------------------------------------------------------------- GET /tree
async def test_member_sees_whole_tree_in_dfs_order_without_emails(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    resp = await (await _as(api, db, tree.b)).get("/api/tree")

    nodes = resp.json()
    assert [n["display_name"] for n in nodes] == ["U1", "U2", "U3", "U4", "U5"]
    assert [n["depth"] for n in nodes] == [0, 1, 2, 1, 1]
    assert all(n["email"] is None for n in nodes)


async def test_root_sees_emails(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    nodes = _nodes(await (await _as(api, db, tree.root)).get("/api/tree"))

    assert nodes["U3"]["email"] == "u3@example.com"


@pytest.mark.parametrize(
    ("caller", "managed"),
    [("root", {"U2", "U3", "U4", "U5"}), ("a", {"U3"}), ("b", set[str]()), ("p", set[str]())],
)
async def test_can_manage_is_strict_ancestry(
    api: AsyncClient, db: AsyncSession, tree: Tree, caller: str, managed: set[str]
) -> None:
    nodes = _nodes(await (await _as(api, db, getattr(tree, caller))).get("/api/tree"))

    assert {name for name, n in nodes.items() if n["can_manage"]} == managed


async def test_peer_has_parent_and_inviter_distinct(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    nodes = _nodes(await (await _as(api, db, tree.c)).get("/api/tree"))

    assert nodes["U4"]["parent_id"] == str(tree.root.id)
    assert nodes["U4"]["invited_by"] == {"id": str(tree.a.id), "display_name": "U2", "active": True}
    assert nodes["U1"]["parent_id"] is None
    assert nodes["U1"]["invited_by"] is None


async def test_cut_ancestor_makes_branch_inactive(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    tree.a.revoked_at = datetime.now(UTC)
    await db.flush()

    nodes = _nodes(await (await _as(api, db, tree.root)).get("/api/tree"))

    assert {name: n["active"] for name, n in nodes.items()} == {
        "U1": True,
        "U2": False,
        "U3": False,
        "U4": True,
        "U5": True,
    }
    assert nodes["U2"]["revoked_at"] is not None
    assert nodes["U3"]["revoked_at"] is None  # only the cut node carries the timestamp
    assert nodes["U4"]["invited_by"]["active"] is False


async def test_tree_requires_session(api: AsyncClient, tree: Tree) -> None:
    assert (await api.get("/api/tree")).status_code == 401


# ---------------------------------------------------------------- cut / uncut
async def test_member_cuts_node_in_subtree_and_its_sessions_end(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    await make_session(db, tree.b)
    client = await _as(api, db, tree.a)

    resp = await client.post(f"/api/users/{tree.b.id}/cut", json={})

    assert resp.status_code == 204
    await db.refresh(tree.b)
    assert tree.b.revoked_at is not None
    sessions = select(func.count()).select_from(Session).where(Session.user_id == tree.b.id)
    assert (await db.execute(sessions)).scalar_one() == 0


async def test_cut_deletes_sessions_of_whole_subtree_only(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    for user in (tree.a, tree.b, tree.c):
        await make_session(db, user)
    client = await _as(api, db, tree.root)

    assert (await client.post(f"/api/users/{tree.a.id}/cut", json={})).status_code == 204

    remaining = await db.execute(select(Session.user_id).distinct())
    assert set(remaining.scalars()) == {tree.root.id, tree.c.id}


async def test_cut_member_loses_access_immediately(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    b_token = await make_session(db, tree.b)
    await (await _as(api, db, tree.root)).post(f"/api/users/{tree.a.id}/cut", json={})

    api.cookies.set(SESSION_COOKIE, b_token, domain="snc.test")
    assert (await api.get("/api/tree")).status_code == 401


async def test_cut_is_idempotent_and_keeps_first_timestamp(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    first = datetime.now(UTC) - timedelta(days=3)
    tree.b.revoked_at = first
    await db.flush()

    resp = await (await _as(api, db, tree.a)).post(f"/api/users/{tree.b.id}/cut", json={})

    assert resp.status_code == 204
    await db.refresh(tree.b)
    assert tree.b.revoked_at == first


@pytest.mark.parametrize("target", ["a", "p", "c"])  # self, peer, unrelated
async def test_cannot_cut_outside_strict_subtree(
    api: AsyncClient, db: AsyncSession, tree: Tree, target: str
) -> None:
    resp = await (await _as(api, db, tree.a)).post(
        f"/api/users/{getattr(tree, target).id}/cut", json={}
    )

    assert resp.status_code == 403
    assert resp.json()["code"] == "forbidden"


@pytest.mark.parametrize("caller", ["root", "a"])
async def test_root_cannot_be_cut(
    api: AsyncClient, db: AsyncSession, tree: Tree, caller: str
) -> None:
    resp = await (await _as(api, db, getattr(tree, caller))).post(
        f"/api/users/{tree.root.id}/cut", json={}
    )

    assert resp.status_code == 409
    assert resp.json()["code"] == "cannot_cut_root"


@pytest.mark.parametrize("action", ["cut", "uncut"])
async def test_unknown_user_is_404(
    api: AsyncClient, db: AsyncSession, tree: Tree, action: str
) -> None:
    resp = await (await _as(api, db, tree.root)).post(f"/api/users/{uuid4()}/{action}", json={})

    assert resp.status_code == 404


async def test_uncut_restores_node(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    tree.b.revoked_at = datetime.now(UTC)
    await db.flush()

    resp = await (await _as(api, db, tree.a)).post(f"/api/users/{tree.b.id}/uncut", json={})

    assert resp.status_code == 204
    await db.refresh(tree.b)
    assert tree.b.revoked_at is None


async def test_uncut_of_active_node_is_noop(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    resp = await (await _as(api, db, tree.a)).post(f"/api/users/{tree.b.id}/uncut", json={})

    assert resp.status_code == 204


async def test_peer_inviter_cannot_uncut_their_peer(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    tree.p.revoked_at = datetime.now(UTC)
    await db.flush()

    resp = await (await _as(api, db, tree.a)).post(f"/api/users/{tree.p.id}/uncut", json={})

    assert resp.status_code == 403


# ---------------------------------------------------------------- PATCH /users/{id}
async def test_manager_toggles_can_invite(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    resp = await (await _as(api, db, tree.a)).patch(
        f"/api/users/{tree.b.id}", json={"can_invite": False}
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == str(tree.b.id)
    assert body["can_invite"] is False
    assert body["can_manage"] is True
    assert body["email"] is None  # a is not root
    await db.refresh(tree.b)
    assert tree.b.can_invite is False


async def test_non_manager_cannot_toggle_can_invite(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    resp = await (await _as(api, db, tree.a)).patch(
        f"/api/users/{tree.p.id}", json={"can_invite": False}
    )

    assert resp.status_code == 403


async def test_toggle_unknown_user_is_404(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    resp = await (await _as(api, db, tree.root)).patch(
        f"/api/users/{uuid4()}", json={"can_invite": False}
    )

    assert resp.status_code == 404


async def test_toggle_requires_boolean(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    resp = await (await _as(api, db, tree.root)).patch(
        f"/api/users/{tree.b.id}", json={"can_invite": "no"}
    )

    assert resp.status_code == 422


# ---------------------------------------------------------------- POST /invites
async def test_create_invite_defaults_to_child(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    before = datetime.now(UTC)

    resp = await (await _as(api, db, tree.a)).post("/api/invites", json={})

    assert resp.status_code == 201
    body = resp.json()
    token = body["token"]
    assert len(token) >= 22  # >= 128 bits, base64url
    assert body["url"] == f"http://localhost:5173/i/{token}"
    assert body["invite"]["placement"] == "child"
    assert body["invite"]["status"] == "pending"
    assert body["invite"]["redeemed_by"] is None
    row = (
        await db.execute(select(Invite).where(Invite.token_hash == hash_token(token)))
    ).scalar_one()
    assert row.inviter_id == tree.a.id
    assert row.placement == "child"
    ttl = timedelta(seconds=INVITE_TTL_SECONDS)
    assert before + ttl <= row.expires_at <= datetime.now(UTC) + ttl


async def test_member_creates_peer_invite(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    resp = await (await _as(api, db, tree.a)).post("/api/invites", json={"placement": "peer"})

    assert resp.status_code == 201
    assert resp.json()["invite"]["placement"] == "peer"


async def test_root_cannot_create_peer_invite(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    resp = await (await _as(api, db, tree.root)).post("/api/invites", json={"placement": "peer"})

    assert resp.status_code == 422
    assert resp.json()["code"] == "validation_failed"


async def test_member_without_can_invite_is_refused(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    tree.b.can_invite = False
    await db.flush()

    resp = await (await _as(api, db, tree.b)).post("/api/invites", json={})

    assert resp.status_code == 403
    assert resp.json()["code"] == "cannot_invite"


async def test_unknown_placement_is_422(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    resp = await (await _as(api, db, tree.a)).post("/api/invites", json={"placement": "sibling"})

    assert resp.status_code == 422


async def test_cannot_toggle_own_can_invite(api: AsyncClient, db: AsyncSession, tree: Tree) -> None:
    resp = await (await _as(api, db, tree.a)).patch(
        f"/api/users/{tree.a.id}", json={"can_invite": True}
    )

    assert resp.status_code == 403


async def test_root_manages_nodes_below_a_cut_ancestor(
    api: AsyncClient, db: AsyncSession, tree: Tree
) -> None:
    """Manage rule depends on the caller's activeness, not the target's: root can still cut,
    uncut and edit b while b's parent a is cut."""
    tree.a.revoked_at = datetime.now(UTC)
    await db.flush()
    client = await _as(api, db, tree.root)

    assert (await client.post(f"/api/users/{tree.b.id}/cut", json={})).status_code == 204
    assert (await client.post(f"/api/users/{tree.b.id}/uncut", json={})).status_code == 204
    resp = await client.patch(f"/api/users/{tree.b.id}", json={"can_invite": False})

    assert resp.status_code == 200
    assert resp.json()["active"] is False  # a is still cut
