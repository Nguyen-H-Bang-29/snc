"""Session cookie → current user, with the invite-tree activeness check (SPEC §4).

``active(user)`` (snc.tree.active_clause) is evaluated in the same query that resolves the
session, so revocation takes effect on the very next request.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Final
from uuid import UUID

from fastapi import Cookie, Depends, Response
from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from snc.db import DbSession
from snc.errors import ApiError
from snc.models import Impersonation, Session, User
from snc.settings import IMPERSONATOR_COOKIE, SESSION_COOKIE, SESSION_TTL_SECONDS
from snc.tokens import hash_token, new_token
from snc.tree import active_clause

__all__ = ["CurrentUser", "Principal", "current_principal", "hash_token", "new_token"]

# Refresh last_seen/expires_at at most this often, to avoid a write on every request.
_TOUCH_INTERVAL: Final = timedelta(hours=1)


@dataclass(frozen=True, slots=True)
class Impersonator:
    """The manager acting as the caller (SPEC §4 Impersonation)."""

    impersonation_id: int
    user_id: UUID
    display_name: str


@dataclass(frozen=True, slots=True)
class Principal:
    """The authenticated, active caller. While impersonated, the caller is the target."""

    user_id: UUID
    path: str
    is_root: bool
    can_invite: bool
    session_hash: bytes  # SHA-256 of the cookie token (logout, "sign out other sessions")
    impersonator: Impersonator | None = None


def set_session_cookie(
    response: Response,
    token: str,
    *,
    name: str = SESSION_COOKIE,
    max_age: int = SESSION_TTL_SECONDS,
) -> None:
    """``__Host-`` prefix forces Secure + Path=/ + no Domain (RFC 6265bis §4.1.3.2)."""
    response.set_cookie(
        name, token, max_age=max_age, path="/", secure=True, httponly=True, samesite="lax"
    )


def clear_session_cookie(response: Response, *, name: str = SESSION_COOKIE) -> None:
    response.delete_cookie(name, path="/", secure=True, httponly=True, samesite="lax")


def clear_impersonator_cookie(response: Response) -> None:
    clear_session_cookie(response, name=IMPERSONATOR_COOKIE)


async def issue_session(db: AsyncSession, response: Response, user_id: UUID) -> None:
    """Create a session row and set its cookie (sign-in by any method)."""
    token = new_token()
    now = datetime.now(UTC)
    db.add(
        Session(
            token_hash=hash_token(token),
            user_id=user_id,
            created_at=now,
            last_seen_at=now,
            expires_at=now + timedelta(seconds=SESSION_TTL_SECONDS),
        )
    )
    await db.flush()
    set_session_cookie(response, token)
    # A leftover actor token from an impersonation on this browser must not survive a sign-in:
    # endImpersonation would otherwise restore it over the new user's session.
    clear_impersonator_cookie(response)


async def end_sessions(db: AsyncSession, user_id: UUID) -> None:
    """Sign the user out everywhere (SPEC §4: setting or resetting a password)."""
    await db.execute(delete(Session).where(Session.user_id == user_id))


async def end_other_sessions(db: AsyncSession, user_id: UUID, keep: bytes) -> None:
    """Sign the user out everywhere except the session making the request (SPEC §4 Password)."""
    await db.execute(delete(Session).where(Session.user_id == user_id, Session.token_hash != keep))


async def end_session(db: AsyncSession, token_hash: bytes) -> None:
    await db.execute(delete(Session).where(Session.token_hash == token_hash))


async def resolve(db: AsyncSession, token: str) -> Principal | None:
    """The active principal behind a raw session token, or None. Read-only (no sliding)."""
    found = await _lookup(db, token)
    return None if found is None else found[0]


async def _lookup(db: AsyncSession, token: str) -> tuple[Principal, datetime] | None:
    """(principal, session last_seen_at) for a live session of an active user.

    An impersonation session additionally needs its impersonation not ended and the actor to
    still be active and a strict ancestor of the target (SPEC §4), all in the same statement.
    """
    token_hash = hash_token(token)
    actor = aliased(User)
    row = (
        await db.execute(
            select(
                User.id,
                User.path,
                User.parent_id,
                User.can_invite,
                Session.last_seen_at,
                Impersonation.id.label("imp_id"),
                actor.id.label("actor_id"),
                actor.display_name.label("actor_name"),
            )
            .join(Session, Session.user_id == User.id)
            .outerjoin(Impersonation, Impersonation.id == Session.impersonation_id)
            .outerjoin(actor, actor.id == Impersonation.actor_id)
            .where(
                Session.token_hash == token_hash,
                Session.expires_at > datetime.now(UTC),
                active_clause(User),
                or_(
                    Session.impersonation_id.is_(None),
                    and_(
                        Impersonation.ended_at.is_(None),
                        active_clause(actor),
                        actor.path.op("@>")(User.path),
                        actor.id != User.id,
                    ),
                ),
            )
        )
    ).one_or_none()
    if row is None:
        return None
    impersonator = (
        None
        if row.imp_id is None
        else Impersonator(
            impersonation_id=row.imp_id, user_id=row.actor_id, display_name=row.actor_name
        )
    )
    principal = Principal(
        user_id=row.id,
        path=row.path,
        is_root=row.parent_id is None,
        can_invite=row.can_invite,
        session_hash=token_hash,
        impersonator=impersonator,
    )
    return principal, row.last_seen_at


async def current_principal(
    db: DbSession,
    response: Response,
    token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> Principal:
    """Resolve and slide the session; 401 if missing, expired, or the user is cut.
    Impersonation sessions never slide (SPEC §4: 1 h from the start)."""
    if not token:
        raise ApiError(401, "unauthenticated")
    found = await _lookup(db, token)
    if found is None:
        raise ApiError(401, "unauthenticated")
    principal, last_seen_at = found
    now = datetime.now(UTC)
    if principal.impersonator is None and now - last_seen_at >= _TOUCH_INTERVAL:
        await db.execute(
            update(Session)
            .where(Session.token_hash == principal.session_hash)
            .values(last_seen_at=now, expires_at=now + timedelta(seconds=SESSION_TTL_SECONDS))
        )
        set_session_cookie(response, token)  # slide the browser-side expiry too
    return principal


CurrentUser = Annotated[Principal, Depends(current_principal)]
