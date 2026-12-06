"""Manager-issued password reset links (SPEC §4 *Reset links*, story A9).

A manager (SPEC §4 manage rule) creates a one-time link for a member who has lost both their
password and access to their email, and sends it over Zalo/Messenger. Token: 32 random bytes on
the wire, SHA-256 at rest (like sessions and invites), single use, 24 h. A new link replaces any
unused one; the partial unique index ``ix_password_resets_one_live_per_user`` backs that up.
The link is as sensitive as a session, so it is only valid while its target is active.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from snc import passwords
from snc.errors import ApiError
from snc.models import PasswordReset, User
from snc.tokens import hash_token, new_token
from snc.tree import Caller, active_clause, manages

RESET_TTL: Final = timedelta(hours=24)


@dataclass(frozen=True, slots=True)
class ResetView:
    user: User
    created_by_name: str
    expires_at: datetime


async def create(db: AsyncSession, caller: Caller, target_id: UUID) -> tuple[PasswordReset, str]:
    """404 for an unknown user, 403 unless the caller manages the target (never self or root)."""
    # Lock the target so two managers creating links at once serialise instead of colliding on
    # the one-live-link index (the loser would otherwise get a 500).
    target = (
        await db.execute(select(User).where(User.id == target_id).with_for_update())
    ).scalar_one_or_none()
    if target is None:
        raise ApiError(404, "not_found")
    if not manages(caller, target.path):
        raise ApiError(403, "forbidden")
    await db.execute(
        delete(PasswordReset).where(
            PasswordReset.user_id == target.id, PasswordReset.consumed_at.is_(None)
        )
    )
    token = new_token()
    now = datetime.now(UTC)
    row = PasswordReset(
        token_hash=hash_token(token),
        user_id=target.id,
        created_by=caller.user_id,
        expires_at=now + RESET_TTL,
        created_at=now,
    )
    db.add(row)
    await db.flush()
    return row, token


async def _live(db: AsyncSession, token: str, *, lock: bool) -> tuple[PasswordReset, ResetView]:
    creator = aliased(User)
    stmt = (
        select(PasswordReset, User, creator.display_name)
        .join(User, User.id == PasswordReset.user_id)
        .join(creator, creator.id == PasswordReset.created_by)
        .where(
            PasswordReset.token_hash == hash_token(token),
            PasswordReset.consumed_at.is_(None),
            PasswordReset.expires_at > datetime.now(UTC),
            active_clause(User),
        )
    )
    if lock:  # two concurrent redeems: the second waits, then sees consumed_at and fails
        stmt = stmt.with_for_update(of=PasswordReset)
    row = (await db.execute(stmt)).one_or_none()
    if row is None:
        raise ApiError(400, "reset_invalid")
    reset, user, creator_name = row
    return reset, ResetView(user=user, created_by_name=creator_name, expires_at=reset.expires_at)


async def lookup(db: AsyncSession, token: str) -> ResetView:
    """400 reset_invalid if unknown, expired, used, replaced, or its user is cut."""
    _, view = await _live(db, token, lock=False)
    return view


async def redeem(db: AsyncSession, token: str, new_password: str) -> User:
    """Consume the link and set the password. The caller ends the user's sessions and signs in.

    Order: cheap unlocked check (bogus tokens never reach Argon2), then hash while holding no row
    lock, then lock and re-check (single use under concurrency).
    """
    await _live(db, token, lock=False)
    password_hash = await passwords.hash_password_async(new_password)
    reset, view = await _live(db, token, lock=True)
    now = datetime.now(UTC)
    reset.consumed_at = now
    view.user.password_hash = password_hash
    view.user.password_set_at = now
    await db.flush()
    return view.user
