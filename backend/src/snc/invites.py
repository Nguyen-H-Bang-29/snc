"""Invites (SPEC §4 *Invites*, *Placement*; stories A1, A2, A5): create, look up, list, revoke,
and join.

An invite is reusable (SPEC v0.23): redeeming it changes nothing on the invite, and each user
it creates points back at it (``users.invite_id``). ``join`` is the one place a user is created
from an invite; OTP sign-in and password signup both go through it, so placement and the
"active" rule are enforced identically.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final, Literal
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from snc.errors import ApiError
from snc.models import Invite, InvitePlacement, User
from snc.settings import INVITE_TTL_SECONDS
from snc.tokens import hash_token, new_token
from snc.tree import Caller, active_clause

_DISPLAY_NAME_MAX: Final = 40  # schemas.common.DisplayName

InviteStatus = Literal["active", "expired", "revoked"]


async def lock_email(db: AsyncSession, email: str) -> None:
    """Serialise work on one address for this transaction (advisory lock): OTP counters, and
    two signups racing on one email (the loser then sees email_taken, not a unique-key 500)."""
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(lower(:e), 0))"), {"e": email}
    )


async def create(
    db: AsyncSession, caller: Caller, placement: InvitePlacement
) -> tuple[Invite, str]:
    """Insert an invite; returns the row and the raw token (only its hash is stored, so the link
    cannot be shown again).

    Placement is decided now but applied at each redemption: ``peer`` places the invitee under the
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


def status_of(invite: Invite, now: datetime) -> InviteStatus:
    """``active`` = people can still join with it, however many already have."""
    if invite.revoked_at is not None:
        return "revoked"
    if invite.expires_at <= now:
        return "expired"
    return "active"


async def _by_token(
    db: AsyncSession, token: str, *, lock: bool
) -> tuple[Invite, User, bool] | None:
    """Invite, its inviter, and whether the inviter is active."""
    stmt = (
        select(Invite, User, active_clause(User))
        .join(User, User.id == Invite.inviter_id)
        .where(Invite.token_hash == hash_token(token))
    )
    if lock:
        # FOR SHARE: joins through one link never wait for each other, but a join and a revoke
        # (FOR UPDATE) serialise, so nobody slips in after the revoke committed.
        stmt = stmt.with_for_update(read=True, of=Invite)
    row = (await db.execute(stmt)).one_or_none()
    return None if row is None else (row[0], row[1], bool(row[2]))


async def live(db: AsyncSession, token: str, *, lock: bool = False) -> tuple[Invite, User] | None:
    """The invite and inviter if redeemable now: active and the inviter active."""
    found = await _by_token(db, token, lock=lock)
    if found is None:
        return None
    invite, inviter, inviter_active = found
    if status_of(invite, datetime.now(UTC)) != "active" or not inviter_active:
        return None
    return invite, inviter


async def lookup(db: AsyncSession, token: str) -> tuple[Invite, User]:
    """lookupInvite: unknown, expired, revoked or inviter cut → 404 invite_invalid."""
    found = await live(db, token)
    if found is None:
        raise ApiError(404, "invite_invalid")
    return found


async def require_live(db: AsyncSession, token: str, *, lock: bool = False) -> tuple[Invite, User]:
    """Like ``live``, but raises 400 invite_invalid for an unknown, expired or revoked invite, or
    one whose inviter was cut."""
    found = await live(db, token, lock=lock)
    if found is None:
        raise ApiError(400, "invite_invalid")
    return found


def default_display_name(email: str) -> str:
    """Prefill for the confirm-display-name step (A2); the user edits it via PATCH /me."""
    return (email.partition("@")[0] or "Thành viên")[:_DISPLAY_NAME_MAX]


async def join(
    db: AsyncSession,
    token: str,
    email: str,
    *,
    password_hash: str | None = None,
    email_verified: bool,
) -> User:
    """Create the user under the invite's placement and record the invite on them (caller holds
    ``lock_email``). The invite row is not written, so any number of people can join with it."""
    invite, inviter = await require_live(db, token, lock=True)
    now = datetime.now(UTC)
    if (await db.execute(select(User.id).where(User.email == email))).first() is not None:
        raise ApiError(409, "email_taken")

    parent = inviter
    if invite.placement == "peer":
        if inviter.parent_id is None:  # create() forbids this; guard against old rows
            raise ApiError(400, "invite_invalid")
        parent = await db.get_one(User, inviter.parent_id)

    user_id = uuid.uuid4()
    user = User(
        id=user_id,
        display_name=default_display_name(email),
        email=email,
        parent_id=parent.id,
        invited_by=inviter.id,
        invite_id=invite.id,
        path=f"{parent.path}.u{user_id.hex}",
        password_hash=password_hash,
        password_set_at=now if password_hash is not None else None,
        email_verified_at=now if email_verified else None,
        created_at=now,
    )
    db.add(user)
    await db.flush()
    await db.refresh(user)  # server defaults (can_invite)
    return user


@dataclass(frozen=True, slots=True)
class Joined:
    """Someone who joined through an invite; ``joined_at`` is their account's creation time."""

    user_id: UUID
    display_name: str
    active: bool
    joined_at: datetime


@dataclass(frozen=True, slots=True)
class InviteView:
    invite: Invite
    status: InviteStatus
    joined: tuple[Joined, ...]  # oldest first


async def list_for(db: AsyncSession, caller: Caller) -> list[InviteView]:
    """listInvites: the caller's own invites, newest first, each with everyone who joined through
    it (A5). Two queries, not one per invite."""
    own = list(
        await db.scalars(
            select(Invite)
            .where(Invite.inviter_id == caller.user_id)
            .order_by(Invite.created_at.desc(), Invite.id)
        )
    )
    members = await db.execute(
        select(User.invite_id, User.id, User.display_name, active_clause(User), User.created_at)
        .where(User.invite_id.in_([inv.id for inv in own]))
        .order_by(User.created_at, User.id)
    )
    joined: dict[UUID, list[Joined]] = {}
    for invite_id, user_id, name, active, created_at in members:
        if invite_id is None:  # unreachable (the IN filter), but the column is nullable
            continue
        joined.setdefault(invite_id, []).append(Joined(user_id, name, bool(active), created_at))
    now = datetime.now(UTC)
    return [
        InviteView(invite=inv, status=status_of(inv, now), joined=tuple(joined.get(inv.id, ())))
        for inv in own
    ]


async def revoke(db: AsyncSession, caller: Caller, invite_id: UUID) -> None:
    """revokeInvite: own invites only (others' → 404, so ids are not probeable). It stops further
    joins and leaves those who joined untouched; revoking twice, or an expired invite, is a
    harmless 204."""
    invite = (
        await db.execute(
            select(Invite)
            .where(Invite.id == invite_id, Invite.inviter_id == caller.user_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if invite is None:
        raise ApiError(404, "not_found")
    if invite.revoked_at is None:
        invite.revoked_at = datetime.now(UTC)
        await db.flush()
