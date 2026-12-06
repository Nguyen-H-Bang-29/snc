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
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from snc.db import DbSession
from snc.errors import ApiError
from snc.models import Session, User
from snc.settings import SESSION_COOKIE, SESSION_TTL_SECONDS
from snc.tokens import hash_token, new_token
from snc.tree import active_clause

__all__ = ["CurrentUser", "Principal", "current_principal", "hash_token", "new_token"]

# Refresh last_seen/expires_at at most this often, to avoid a write on every request.
_TOUCH_INTERVAL: Final = timedelta(hours=1)


@dataclass(frozen=True, slots=True)
class Principal:
    """The authenticated, active caller."""

    user_id: UUID
    path: str
    is_root: bool
    can_invite: bool
    session_hash: bytes  # SHA-256 of the cookie token (logout, "sign out other sessions")


def set_session_cookie(response: Response, token: str) -> None:
    """``__Host-`` prefix forces Secure + Path=/ + no Domain (RFC 6265bis §4.1.3.2)."""
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_TTL_SECONDS,
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="lax")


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


async def end_sessions(db: AsyncSession, user_id: UUID) -> None:
    """Sign the user out everywhere (SPEC §4: setting or resetting a password)."""
    await db.execute(delete(Session).where(Session.user_id == user_id))


async def end_other_sessions(db: AsyncSession, user_id: UUID, keep: bytes) -> None:
    """Sign the user out everywhere except the session making the request (SPEC §4 Password)."""
    await db.execute(delete(Session).where(Session.user_id == user_id, Session.token_hash != keep))


async def end_session(db: AsyncSession, token_hash: bytes) -> None:
    await db.execute(delete(Session).where(Session.token_hash == token_hash))


async def current_principal(
    db: DbSession,
    response: Response,
    token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> Principal:
    """Resolve and slide the session; 401 if missing, expired, or the user is cut."""
    if not token:
        raise ApiError(401, "unauthenticated")
    now = datetime.now(UTC)
    token_hash = hash_token(token)

    row = (
        await db.execute(
            select(User.id, User.path, User.parent_id, User.can_invite, Session.last_seen_at)
            .join(Session, Session.user_id == User.id)
            .where(Session.token_hash == token_hash, Session.expires_at > now, active_clause(User))
        )
    ).one_or_none()
    if row is None:
        raise ApiError(401, "unauthenticated")

    if now - row.last_seen_at >= _TOUCH_INTERVAL:
        await db.execute(
            update(Session)
            .where(Session.token_hash == token_hash)
            .values(last_seen_at=now, expires_at=now + timedelta(seconds=SESSION_TTL_SECONDS))
        )
        set_session_cookie(response, token)  # slide the browser-side expiry too

    return Principal(
        user_id=row.id,
        path=row.path,
        is_root=row.parent_id is None,
        can_invite=row.can_invite,
        session_hash=token_hash,
    )


CurrentUser = Annotated[Principal, Depends(current_principal)]
