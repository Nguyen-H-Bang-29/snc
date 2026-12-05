"""Row builders for DB tests. Labels double as ltree labels (``u1``, ``u1.u2``)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from snc.auth import hash_token, new_token
from snc.models import Session, User


async def make_user(
    db: AsyncSession,
    label: str,
    parent: User | None = None,
    *,
    invited_by: User | None = None,
) -> User:
    """Insert a node under ``parent``. ``invited_by`` defaults to ``parent`` (a child invite);
    pass a different inviter to model a peer invite (SPEC §4 Placement)."""
    user = User(
        display_name=label.upper(),
        email=f"{label}@example.com",
        path=f"{parent.path}.{label}" if parent else label,
        parent_id=parent.id if parent else None,
        invited_by=(invited_by or parent).id if parent else None,
    )
    db.add(user)
    await db.flush()
    return user


async def make_session(db: AsyncSession, user: User, *, ttl: timedelta = timedelta(days=30)) -> str:
    """Create a session for ``user``; returns the raw cookie token."""
    token = new_token()
    db.add(
        Session(token_hash=hash_token(token), user_id=user.id, expires_at=datetime.now(UTC) + ttl)
    )
    await db.flush()
    return token
