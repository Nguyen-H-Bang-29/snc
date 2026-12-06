"""Email one-time codes (SPEC §4 *OTP*, *Delivery failure*; stories A2/A3).

Rules implemented here:

- 6 digits, 10 min TTL, single use, at most 5 wrong attempts per code.
- At most 5 requests per email per rolling hour → 429 with ``Retry-After``. Every well-formed
  request counts, whether or not a code is sent, so the 429 itself cannot reveal which emails
  have accounts (otherwise only real accounts would ever hit the limit).
- A code is *sent* only to an active user's email, or to anyone holding a valid invite.
- Only the newest live code for an email is accepted; requesting a new one supersedes the old.
- Delivery (SPEC v0.10): the code is committed and the mail sent *after* the response
  (``deliver``), so response time does not depend on eligibility. 503 ``email_unavailable``
  only while the relay is known down (snc.mail.health), for every address alike.

Codes are stored as SHA-256 over ``email:code`` (bound to the address). A 10^6 code space is
brute-forceable offline from a DB dump, but such a code is useless after its ≤ 10 min TTL, so an
HMAC pepper (one more secret to manage) buys little at this scale.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from snc.errors import ApiError
from snc.mail.contract import EmailDeliveryError, EmailSender, OutgoingEmail, mask_address
from snc.mail.health import RelayHealth
from snc.mail.templates import otp_email
from snc.models import EmailOtp, Invite, User
from snc.tokens import hash_token
from snc.tree import active_clause

log = logging.getLogger("snc.otp")

OTP_TTL: Final = timedelta(minutes=10)
MAX_ATTEMPTS: Final = 5
SENDS_PER_WINDOW: Final = 5
SEND_WINDOW: Final = timedelta(hours=1)
_DISPLAY_NAME_MAX: Final = 40  # schemas.common.DisplayName


def _code_hash(email: str, code: str) -> bytes:
    return hashlib.sha256(f"{email.lower()}:{code}".encode()).digest()


def _new_code() -> str:
    return f"{secrets.randbelow(10**6):06d}"


async def _lock_email(db: AsyncSession, email: str) -> None:
    """Serialise requests/verifies for one address (transaction-scoped advisory lock), so the
    rate-limit count and the attempt counter cannot race."""
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(lower(:e), 0))"), {"e": email}
    )


async def _active_user_exists(db: AsyncSession, email: str) -> bool:
    stmt = select(User.id).where(User.email == email, active_clause(User))
    return (await db.execute(stmt)).first() is not None


async def _live_invite(db: AsyncSession, token: str, *, lock: bool) -> tuple[Invite, User] | None:
    """Unredeemed, unrevoked, unexpired invite whose inviter is active (SPEC §4 Placement)."""
    stmt = (
        select(Invite, User)
        .join(User, User.id == Invite.inviter_id)
        .where(
            Invite.token_hash == hash_token(token),
            Invite.redeemed_at.is_(None),
            Invite.revoked_at.is_(None),
            Invite.expires_at > datetime.now(UTC),
            active_clause(User),
        )
    )
    if lock:  # two invitees racing on one token: the loser re-reads it as redeemed
        stmt = stmt.with_for_update(of=Invite)
    row = (await db.execute(stmt)).one_or_none()
    return None if row is None else (row[0], row[1])


async def _enforce_send_limit(db: AsyncSession, email: str, now: datetime) -> None:
    oldest, count = (
        await db.execute(
            select(func.min(EmailOtp.created_at), func.count()).where(
                EmailOtp.email == email, EmailOtp.created_at > now - SEND_WINDOW
            )
        )
    ).one()
    if count >= SENDS_PER_WINDOW:
        retry = max(1, int((oldest + SEND_WINDOW - now).total_seconds()) + 1)
        raise ApiError(429, "rate_limited", headers={"Retry-After": str(retry)})


@dataclass(frozen=True, slots=True)
class PendingSend:
    """A committed code whose mail still has to go out (see ``deliver``)."""

    otp_id: int
    email: OutgoingEmail


async def request_code(
    db: AsyncSession, health: RelayHealth, email: str, invite_token: str | None
) -> PendingSend | None:
    """Record a code; return the mail to send after the response if the address is eligible.

    Raises 503 ``email_unavailable`` while the relay is known down (checked first, so it never
    depends on the address) and 429 past the per-email limit.
    """
    now = datetime.now(UTC)
    retry = health.retry_after(now)
    if retry is not None:
        raise ApiError(
            503,
            "email_unavailable",
            "Email delivery is temporarily unavailable.",
            headers={"Retry-After": str(retry)},
        )
    await _lock_email(db, email)
    await _enforce_send_limit(db, email, now)

    eligible = await _active_user_exists(db, email) or (
        invite_token is not None and await _live_invite(db, invite_token, lock=False) is not None
    )
    code = _new_code()
    row = EmailOtp(
        email=email, code_hash=_code_hash(email, code), expires_at=now + OTP_TTL, created_at=now
    )
    db.add(row)
    await db.flush()
    if not eligible:
        return None  # row kept: counts toward the limit; nobody knows the code
    ttl_minutes = int(OTP_TTL.total_seconds() // 60)
    return PendingSend(otp_id=row.id, email=otp_email(email, code, ttl_minutes=ttl_minutes))


async def deliver(
    pending: PendingSend,
    sender: EmailSender,
    health: RelayHealth,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    """Background half of ``request_code``; never raises (nobody is waiting for it).

    Transient failure (after the sender's own retries): feed the breaker and delete the row, so
    the failed send does not consume the budget. Permanent rejection: the relay is up, the
    mailbox is not; log it and keep the row.
    """
    who = mask_address(pending.email.to)
    try:
        await sender.send(pending.email)
    except EmailDeliveryError as exc:
        if exc.permanent:
            health.record_success()
            log.warning("OTP to %s permanently rejected: %s", who, exc)
            return
        health.record_transient_failure(datetime.now(UTC))
        log.warning("OTP to %s not delivered (relay unavailable): %s", who, exc)
        try:
            async with sessions() as s, s.begin():
                await s.execute(delete(EmailOtp).where(EmailOtp.id == pending.otp_id))
        except SQLAlchemyError:
            log.exception("could not discard undelivered OTP row %d", pending.otp_id)
        return
    health.record_success()


@dataclass(frozen=True, slots=True)
class Verified:
    user: User
    is_new: bool


async def check_code(db: AsyncSession, email: str, code: str) -> bool:
    """Consume the newest live code if it matches; count a failed attempt otherwise.

    The caller must COMMIT before raising on ``False``, or the attempt increment is rolled back
    and the 5-attempt limit never bites.
    """
    now = datetime.now(UTC)
    await _lock_email(db, email)
    row = (
        await db.execute(
            select(EmailOtp)
            .where(
                EmailOtp.email == email,
                EmailOtp.consumed_at.is_(None),
                EmailOtp.expires_at > now,
            )
            .order_by(EmailOtp.created_at.desc(), EmailOtp.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if row is None or row.attempts >= MAX_ATTEMPTS:
        return False
    if not hmac.compare_digest(row.code_hash, _code_hash(email, code)):
        row.attempts += 1
        await db.flush()
        return False
    row.consumed_at = now
    # Older, superseded codes for this address can never be used again.
    await db.execute(
        delete(EmailOtp).where(
            EmailOtp.email == email, EmailOtp.consumed_at.is_(None), EmailOtp.id != row.id
        )
    )
    await db.flush()
    return True


def _default_display_name(email: str) -> str:
    """Prefill for the confirm-display-name step (A2); the user edits it via PATCH /me."""
    return (email.partition("@")[0] or "Thành viên")[:_DISPLAY_NAME_MAX]


async def sign_in_or_join(db: AsyncSession, email: str, invite_token: str | None) -> Verified:
    """After a valid code: sign in the existing active user (email now verified), or create the
    user from the invite (SPEC §4 Placement). 400 ``invite_invalid`` otherwise, including for a
    cut user: their email is taken, so an invite cannot create a second account for it."""
    now = datetime.now(UTC)
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user is not None:
        active = (
            await db.execute(select(User.id).where(User.id == user.id, active_clause(User)))
        ).first()
        if active is None:
            raise ApiError(400, "invite_invalid")
        if user.email_verified_at is None:
            user.email_verified_at = now
            await db.flush()
        return Verified(user=user, is_new=False)

    found = None if invite_token is None else await _live_invite(db, invite_token, lock=True)
    if found is None:
        raise ApiError(400, "invite_invalid")
    invite, inviter = found
    parent = inviter
    if invite.placement == "peer":
        if inviter.parent_id is None:  # create_invite forbids this; guard against old rows
            raise ApiError(400, "invite_invalid")
        parent = await db.get_one(User, inviter.parent_id)

    user_id = uuid.uuid4()
    user = User(
        id=user_id,
        display_name=_default_display_name(email),
        email=email,
        parent_id=parent.id,
        invited_by=inviter.id,
        path=f"{parent.path}.u{user_id.hex}",
        email_verified_at=now,
        created_at=now,
    )
    db.add(user)
    await db.flush()
    invite.redeemed_by = user.id
    invite.redeemed_at = now
    await db.flush()
    await db.refresh(user)  # server defaults (can_invite)
    return Verified(user=user, is_new=True)
