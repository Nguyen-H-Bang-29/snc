"""Password sign-in, signup and change (SPEC §4 *Password*; stories A2, A3, A8).

Throttle: 10 failures per account per 15 min → 429 with Retry-After, checked *before* any hash
runs. "Account" is the lower-cased email, known or not, so the 429 itself does not reveal which
emails exist. Kept in process (snc.ratelimit), like the per-IP budget; a success clears it.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from snc import invites, passwords
from snc.errors import ApiError
from snc.models import User
from snc.ratelimit import SlidingWindow
from snc.tree import active_clause

FAILURE_LIMIT: Final = 10
FAILURE_WINDOW: Final = timedelta(minutes=15)


def new_failure_limiter() -> SlidingWindow:
    return SlidingWindow(FAILURE_LIMIT, FAILURE_WINDOW)


def _key(email: str) -> str:
    return email.casefold()


def _check_throttle(failures: SlidingWindow, email: str) -> None:
    retry = failures.retry_after(_key(email), datetime.now(UTC))
    if retry is not None:
        raise ApiError(429, "rate_limited", headers={"Retry-After": str(retry)})


async def login(db: AsyncSession, failures: SlidingWindow, email: str, password: str) -> User:
    """passwordLogin. Unknown email, no password set, cut account and wrong password are all the
    same 400 credentials_invalid after the same Argon2 work (dummy hash when there is no usable
    stored hash), so neither the body nor the timing tells them apart."""
    _check_throttle(failures, email)
    user = (
        await db.execute(select(User).where(User.email == email, active_clause(User)))
    ).scalar_one_or_none()
    stored = user.password_hash if user is not None else None
    if user is None or not await passwords.verify_password_async(stored, password):
        failures.record(_key(email), datetime.now(UTC))
        raise ApiError(400, "credentials_invalid")
    failures.reset(_key(email))
    if stored is not None and passwords.needs_rehash(stored):  # parameters were raised
        user.password_hash = await passwords.hash_password_async(password)
        await db.flush()
    return user


async def signup(db: AsyncSession, email: str, password: str, invite_token: str) -> User:
    """passwordSignup. Invite checks come first (only invite holders can probe email_taken).
    The slow hash runs before the locks are taken, then join() re-checks under them."""
    await invites.require_live(db, invite_token, redeemed_conflict=True)
    password_hash = await passwords.hash_password_async(password)
    await invites.lock_email(db, email)
    return await invites.join(
        db,
        invite_token,
        email,
        password_hash=password_hash,
        email_verified=False,
        redeemed_conflict=True,
    )


async def change(
    db: AsyncSession,
    failures: SlidingWindow,
    user: User,
    current_password: str | None,
    new_password: str,
) -> None:
    """setPassword. The current password is required once one is set (A8); a wrong or missing one
    is 400 credentials_invalid and counts toward the same per-account throttle as login."""
    if user.password_hash is not None:
        _check_throttle(failures, user.email)
        if current_password is None or not await passwords.verify_password_async(
            user.password_hash, current_password
        ):
            failures.record(_key(user.email), datetime.now(UTC))
            raise ApiError(400, "credentials_invalid")
        failures.reset(_key(user.email))
    user.password_hash = await passwords.hash_password_async(new_password)
    user.password_set_at = datetime.now(UTC)
    await db.flush()
