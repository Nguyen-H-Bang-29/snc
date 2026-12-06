"""Managers acting as members they manage (SPEC v0.12 §4 *Impersonation*, story A10).

The impersonation is an ordinary session row for the target, linked to an ``impersonations``
row; ``snc.auth.resolve`` re-checks the manage rule on every request, so cutting the actor (or
the target) ends it at once. The actor's own token waits in ``__Host-snc_impersonator``.
Actions taken meanwhile are the target's; the ``impersonations`` rows are the audit trail.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final, Literal
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from snc.auth import Principal, resolve
from snc.errors import ApiError
from snc.models import Impersonation, Session, User
from snc.tokens import hash_token, new_token
from snc.tree import active_clause, managed_target

TTL: Final = timedelta(hours=1)  # from the start; never slides
HISTORY: Final = timedelta(days=30)  # what a member sees of impersonations of them


def forbid(me: Principal) -> None:
    """Operations that must be the member's own act: 403 while impersonating."""
    if me.impersonator is not None:
        raise ApiError(403, "impersonation_forbidden")


@dataclass(frozen=True, slots=True)
class Started:
    target: User
    token: str  # raw cookie value of the target's impersonation session
    expires_at: datetime
    actor_seconds_left: int  # Max-Age for the parked actor token: the actor session's remainder


async def start(db: AsyncSession, me: Principal, target_id: UUID) -> Started:
    """Order: nested 403, 404, manage-rule 403, cut-target 403."""
    forbid(me)
    target = await managed_target(db, me, target_id)
    active = (await db.execute(select(active_clause(User)).where(User.id == target.id))).scalar()
    if not active:
        raise ApiError(403, "forbidden", "That member is cut.")
    now = datetime.now(UTC)
    actor_expires = (
        await db.execute(select(Session.expires_at).where(Session.token_hash == me.session_hash))
    ).scalar_one()
    row = Impersonation(
        actor_id=me.user_id, target_id=target.id, started_at=now, expires_at=now + TTL
    )
    db.add(row)
    await db.flush()
    token = new_token()
    db.add(
        Session(
            token_hash=hash_token(token),
            user_id=target.id,
            created_at=now,
            last_seen_at=now,
            expires_at=row.expires_at,
            impersonation_id=row.id,
        )
    )
    await db.flush()
    return Started(
        target=target,
        token=token,
        expires_at=row.expires_at,
        actor_seconds_left=max(0, int((actor_expires - now).total_seconds())),
    )


Ended = Principal | Literal["gone", "foreign"]
"""``Principal``: back as the actor. ``"gone"``: the actor's own session is gone. ``"foreign"``:
the current session is not this actor's impersonation (e.g. someone else signed in on this
browser since), so the actor's token must not be restored over it."""


async def end(db: AsyncSession, actor_token: str, session_token: str | None) -> Ended:
    """Close the impersonation behind ``session_token`` and resolve the actor.

    A missing or already deleted session cookie (the 1 h lapsed) is fine. Any other current
    session must be an impersonation started by ``actor_token``'s owner; if that owner's
    session is gone, ending the impersonation this browser holds is still allowed.
    """
    owner = (
        await db.execute(
            select(Session.user_id).where(Session.token_hash == hash_token(actor_token))
        )
    ).scalar()
    current = None
    if session_token:
        current = (
            await db.execute(
                select(Session.impersonation_id, Impersonation.actor_id)
                .outerjoin(Impersonation, Impersonation.id == Session.impersonation_id)
                .where(Session.token_hash == hash_token(session_token))
            )
        ).one_or_none()
    if current is not None:
        if current.impersonation_id is None or (owner is not None and current.actor_id != owner):
            return "foreign"
        imp_id: int = current.impersonation_id
        await db.execute(
            update(Impersonation)
            .where(Impersonation.id == imp_id, Impersonation.ended_at.is_(None))
            .values(ended_at=datetime.now(UTC))
        )
        await db.execute(delete(Session).where(Session.impersonation_id == imp_id))
    actor = await resolve(db, actor_token)
    if actor is None or actor.impersonator is not None:
        return "gone"
    return actor


@dataclass(frozen=True, slots=True)
class Record:
    actor_id: UUID
    actor_name: str
    actor_active: bool
    started_at: datetime
    expires_at: datetime
    ended_at: datetime | None


async def of_target(db: AsyncSession, target_id: UUID) -> list[Record]:
    """Impersonations of ``target_id`` started in the last 30 days, newest first."""
    actor = aliased(User)
    rows = await db.execute(
        select(
            actor.id,
            actor.display_name,
            active_clause(actor).label("active"),
            Impersonation.started_at,
            Impersonation.expires_at,
            Impersonation.ended_at,
        )
        .join(actor, actor.id == Impersonation.actor_id)
        .where(
            Impersonation.target_id == target_id,
            Impersonation.started_at >= datetime.now(UTC) - HISTORY,
        )
        .order_by(Impersonation.started_at.desc(), Impersonation.id.desc())
    )
    return [
        Record(
            actor_id=r.id,
            actor_name=r.display_name,
            actor_active=bool(r.active),
            started_at=r.started_at,
            expires_at=r.expires_at,
            ended_at=r.ended_at,
        )
        for r in rows
    ]
