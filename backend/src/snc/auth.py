"""Session cookie → current user, with the invite-tree activeness check (SPEC §4).

``active(u) ⇔ ¬∃a: a.path @> u.path ∧ a.revoked_at IS NOT NULL`` — evaluated in the same query
that resolves the session, so revocation takes effect on the very next request. With the GiST
index on ``users.path`` the ancestor probe is an index scan; for a tree of depth d it touches
at most d+1 rows (Postgres ltree docs: https://www.postgresql.org/docs/16/ltree.html).
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Final
from uuid import UUID

from fastapi import Cookie, Depends, Response
from sqlalchemy import exists, select, update
from sqlalchemy.orm import aliased

from snc.db import DbSession
from snc.errors import ApiError
from snc.models import Session, User
from snc.settings import SESSION_COOKIE, SESSION_TTL_SECONDS

TOKEN_BYTES: Final = 32  # 256 bits of entropy
# Refresh last_seen/expires_at at most this often, to avoid a write on every request.
_TOUCH_INTERVAL: Final = timedelta(hours=1)


def new_token() -> str:
    """Opaque URL-safe random token for sessions and invites."""
    return secrets.token_urlsafe(TOKEN_BYTES)


def hash_token(token: str) -> bytes:
    """SHA-256 of the token; only the hash is stored (a DB leak yields no usable sessions)."""
    return hashlib.sha256(token.encode()).digest()


@dataclass(frozen=True, slots=True)
class Principal:
    """The authenticated, active caller."""

    user_id: UUID
    path: str
    is_root: bool
    can_invite: bool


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

    ancestor = aliased(User)
    cut_ancestor = exists().where(
        ancestor.path.op("@>")(User.path),
        ancestor.revoked_at.is_not(None),
    )
    row = (
        await db.execute(
            select(User.id, User.path, User.inviter_id, User.can_invite, Session.last_seen_at)
            .join(Session, Session.user_id == User.id)
            .where(Session.token_hash == token_hash, Session.expires_at > now, ~cut_ancestor)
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
        is_root=row.inviter_id is None,
        can_invite=row.can_invite,
    )


CurrentUser = Annotated[Principal, Depends(current_principal)]


async def require_root(principal: CurrentUser) -> Principal:
    """403 unless the caller is the tree root."""
    if not principal.is_root:
        raise ApiError(403, "forbidden")
    return principal


RootUser = Annotated[Principal, Depends(require_root)]
