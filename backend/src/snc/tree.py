"""Invite-tree rules (SPEC §4 *Tree*, *Manage rule*, *Placement*) and the operations built on them.

Paths are ltree label paths (``u1.u7``). Two predicates matter:

- ``active(u) ⇔ ¬∃a: a.path @> u.path ∧ a.revoked_at IS NOT NULL`` (ancestor-or-self not cut).
  Evaluated in SQL so it runs in the same statement as the read it guards; with the GiST index on
  ``users.path`` the probe touches at most depth+1 rows
  (https://www.postgresql.org/docs/16/ltree.html).
- ``manages(c, t) ⇔ active(c) ∧ c.path @> t.path ∧ c ≠ t``. Callers here are a ``Principal``,
  which ``snc.auth`` only yields for active users, so only the strict-ancestor part is checked.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID

from sqlalchemy import ColumnElement, delete, exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from snc.errors import ApiError
from snc.models import Invite, InvitePlacement, Session, User
from snc.settings import INVITE_TTL_SECONDS
from snc.tokens import hash_token, new_token


class Caller(Protocol):
    """What the tree rules need to know about the (already active) caller. ``snc.auth.Principal``
    satisfies it; a Protocol keeps this module free of the auth → tree import."""

    @property
    def user_id(self) -> UUID: ...
    @property
    def path(self) -> str: ...
    @property
    def is_root(self) -> bool: ...
    @property
    def can_invite(self) -> bool: ...


def active_clause(node: type[User]) -> ColumnElement[bool]:
    """SQL ``active(node)`` for ``node`` (``User`` or an alias of it)."""
    ancestor = aliased(User)
    return ~exists().where(ancestor.path.op("@>")(node.path), ancestor.revoked_at.is_not(None))


def is_strict_ancestor(ancestor_path: str, path: str) -> bool:
    """ltree ``a @> p ∧ a ≠ p``: ``a``'s labels are a proper prefix of ``p``'s labels.

    Label-wise, not string-wise: ``u1`` is an ancestor of ``u1.u2`` but not of ``u10``.
    """
    return path.startswith(ancestor_path + ".")


def manages(caller: Caller, target_path: str) -> bool:
    """SPEC §4 manage rule for an active caller: root manages everyone else; members manage
    their strict subtree; nobody manages themselves, an ancestor or a peer."""
    return is_strict_ancestor(caller.path, target_path)


# ---------------------------------------------------------------- reads
@dataclass(frozen=True, slots=True)
class InviterRef:
    id: UUID
    display_name: str
    active: bool


@dataclass(frozen=True, slots=True)
class NodeView:
    """One tree node as seen by a particular caller (wire shape: schemas.identity.TreeNode)."""

    user: User
    active: bool
    invited_by: InviterRef | None
    can_manage: bool
    email_visible: bool

    @property
    def depth(self) -> int:
        return self.user.path.count(".")


async def tree_nodes(
    db: AsyncSession, caller: Caller, *, only: UUID | None = None
) -> list[NodeView]:
    """Every node in DFS order (ltree's btree order sorts each subtree contiguously after its
    root), or just ``only``. Emails are visible to root only."""
    inviter = aliased(User)
    stmt = (
        select(
            User,
            active_clause(User).label("active"),
            inviter.id.label("inv_id"),
            inviter.display_name.label("inv_name"),
            active_clause(inviter).label("inv_active"),
        )
        .outerjoin(inviter, inviter.id == User.invited_by)
        .order_by(User.path)
    )
    if only is not None:
        stmt = stmt.where(User.id == only)
    rows = (await db.execute(stmt)).all()
    return [
        NodeView(
            user=row.User,
            active=row.active,
            invited_by=None
            if row.inv_id is None
            else InviterRef(id=row.inv_id, display_name=row.inv_name, active=row.inv_active),
            can_manage=manages(caller, row.User.path),
            email_visible=caller.is_root,
        )
        for row in rows
    ]


# ---------------------------------------------------------------- mutations
async def _managed_target(
    db: AsyncSession, caller: Caller, target_id: UUID, *, cutting: bool = False
) -> User:
    """Load ``target_id`` and enforce the manage rule. Order: 404, then (for cut) root 409,
    then 403, so "root cannot be cut" is reported as such even to a non-manager."""
    target = await db.get(User, target_id)
    if target is None:
        raise ApiError(404, "not_found")
    if cutting and target.parent_id is None:
        raise ApiError(409, "cannot_cut_root")
    if not manages(caller, target.path):
        raise ApiError(403, "forbidden")
    return target


async def cut(db: AsyncSession, caller: Caller, target_id: UUID) -> None:
    """Revoke ``target`` and end every session in its subtree. Idempotent: an existing
    ``revoked_at`` is kept, so the tree shows when the node was first cut."""
    target = await _managed_target(db, caller, target_id, cutting=True)
    await db.execute(
        update(User)
        .where(User.id == target.id, User.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    subtree = select(User.id).where(User.path.op("<@")(target.path))
    await db.execute(delete(Session).where(Session.user_id.in_(subtree)))


async def uncut(db: AsyncSession, caller: Caller, target_id: UUID) -> None:
    """Clear ``target``'s own revocation. Descendants regain access unless another ancestor is
    still cut (activeness is recomputed from paths, nothing is copied down). Idempotent."""
    target = await _managed_target(db, caller, target_id)
    await db.execute(
        update(User)
        .where(User.id == target.id, User.revoked_at.is_not(None))
        .values(revoked_at=None)
    )


async def set_can_invite(
    db: AsyncSession, caller: Caller, target_id: UUID, *, can_invite: bool
) -> NodeView:
    target = await _managed_target(db, caller, target_id)
    target.can_invite = can_invite
    await db.flush()
    (node,) = await tree_nodes(db, caller, only=target.id)
    return node


async def create_invite(
    db: AsyncSession, caller: Caller, placement: InvitePlacement
) -> tuple[Invite, str]:
    """Insert a single-use invite; returns the row and the raw token (only its hash is stored).

    Placement is decided now but applied at redemption: ``peer`` places the invitee under the
    inviter's parent, which root does not have (422).
    """
    if not caller.can_invite:
        raise ApiError(403, "cannot_invite")
    if placement == "peer" and caller.is_root:
        raise ApiError(422, "validation_failed", "Root has no parent, so it cannot invite peers.")
    token = new_token()
    now = datetime.now(UTC)
    invite = Invite(
        token_hash=hash_token(token),
        inviter_id=caller.user_id,
        placement=placement,
        expires_at=now + timedelta(seconds=INVITE_TTL_SECONDS),
        created_at=now,
    )
    db.add(invite)
    await db.flush()
    return invite, token
