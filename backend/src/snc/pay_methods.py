"""How a member receives money (SPEC §3 A7, §4 *Static QR*, *Payment method resolution*).

Invariant: the creditor of every open bill has a payment method. Removing one's last method while
creditor of an open bill → 409 ``payment_method_in_use``; ``bills.create`` checks the other side
(409 ``creditor_no_payment``). Both take the user's row lock first, so a removal and a bill
creation by the same member serialise and the invariant can't be raced.
"""

from __future__ import annotations

import logging
from uuid import UUID

import anyio.to_thread
from sqlalchemy import Exists, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from snc import media, qrimage
from snc.errors import ApiError
from snc.models import Bill, BillShare, User
from snc.schemas.identity import BankAccount

log = logging.getLogger(__name__)


async def lock_user(db: AsyncSession, user_id: UUID) -> User:
    user = (
        await db.execute(select(User).where(User.id == user_id).with_for_update())
    ).scalar_one_or_none()
    if user is None:
        raise ApiError(401, "unauthenticated")
    return user


def open_bill_as_creditor(user_id: UUID) -> Exists:
    """Not voided, some share unpaid (the creditor's own share is always paid)."""
    unpaid = exists().where(BillShare.bill_id == Bill.id, BillShare.status == "unpaid")
    return exists().where(Bill.creditor_id == user_id, Bill.voided_at.is_(None), unpaid)


def has_method(user: User) -> bool:
    return user.bank_bin is not None or user.pay_qr_key is not None


async def _guard_removal(db: AsyncSession, user: User, *, keeps_method: bool) -> None:
    if keeps_method:
        return
    if (await db.execute(select(open_bill_as_creditor(user.id)))).scalar():
        raise ApiError(
            409,
            "payment_method_in_use",
            "You are the creditor of an open bill; keep a way to receive money.",
        )


async def set_bank(db: AsyncSession, user_id: UUID, bank: BankAccount | None) -> User:
    user = await lock_user(db, user_id)
    if bank is None:
        await _guard_removal(db, user, keeps_method=user.pay_qr_key is not None)
        user.bank_bin = user.bank_account_no = user.bank_account_name = None
    else:
        user.bank_bin = bank.bin
        user.bank_account_no = bank.account_no
        user.bank_account_name = bank.account_name
    await db.flush()
    return user


async def put_qr(
    db: AsyncSession, store: media.MediaStore, user_id: UUID, raw: bytes
) -> tuple[User, str | None]:
    """Re-encode, write a new object, point the row at it. Returns the user and the key it
    replaced, which the caller discards *after* commit (SPEC §4 Media storage)."""
    try:
        data, mime = await anyio.to_thread.run_sync(qrimage.reencode, raw)
    except qrimage.UnsupportedImageError as exc:
        raise ApiError(415, "unsupported_media_type", str(exc)) from exc
    except qrimage.InvalidImageError as exc:
        raise ApiError(422, "validation_failed", str(exc)) from exc
    except qrimage.QrNotFoundError as exc:
        raise ApiError(422, "qr_not_found", str(exc)) from exc
    key = media.new_key(mime)
    try:
        await store.put(key, data, mime)
    except Exception as exc:  # obstore raises its own error tree; any failure = storage down
        log.exception("media: put failed")
        raise ApiError(503, "service_unavailable", "Image storage is unavailable.") from exc
    user = await lock_user(db, user_id)
    old = user.pay_qr_key
    user.pay_qr_key = key
    await db.flush()
    return user, old


async def delete_qr(db: AsyncSession, user_id: UUID) -> str | None:
    """Idempotent. Returns the removed key for the caller to discard after commit."""
    user = await lock_user(db, user_id)
    old = user.pay_qr_key
    if old is None:
        return None
    await _guard_removal(db, user, keeps_method=user.bank_bin is not None)
    user.pay_qr_key = None
    await db.flush()
    return old
