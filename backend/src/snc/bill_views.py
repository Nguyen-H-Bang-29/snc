"""Read side of bills (SPEC §3 C2, C4, C8): wire views of a bill, and the "my bills" list.

State (openapi BillState): ``voided`` if voided; ``settled`` if every non-creditor share is
paid; else ``open``. The creditor's own share is always ``paid`` (SPEC §4 Money), so it never
keeps a bill open.
"""

from __future__ import annotations

import base64
import binascii
from collections.abc import Iterable, Sequence
from uuid import UUID

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from snc.errors import ApiError
from snc.models import Bill, BillLog, BillShare, Event, User
from snc.schemas.bills import (
    Bill as BillOut,
)
from snc.schemas.bills import (
    BillEventRef,
    BillLogEntry,
    BillState,
    BillSummary,
    Share,
    ShareStatus,
)
from snc.schemas.common import UserRef
from snc.tree import active_clause


async def load(db: AsyncSession, bill_id: UUID, *, lock: bool = False) -> Bill:
    stmt = select(Bill).where(Bill.id == bill_id)
    if lock:
        stmt = stmt.with_for_update()
    bill = (await db.execute(stmt)).scalar_one_or_none()
    if bill is None:
        raise ApiError(404, "not_found")
    return bill


async def shares_of(db: AsyncSession, bill_ids: Sequence[UUID]) -> list[BillShare]:
    if not bill_ids:
        return []
    rows = await db.execute(select(BillShare).where(BillShare.bill_id.in_(bill_ids)))
    return list(rows.scalars())


async def user_refs(db: AsyncSession, ids: Iterable[UUID]) -> dict[UUID, UserRef]:
    wanted = set(ids)
    if not wanted:
        return {}
    rows = await db.execute(
        select(User.id, User.display_name, active_clause(User)).where(User.id.in_(wanted))
    )
    return {uid: UserRef(id=uid, display_name=name, active=bool(a)) for uid, name, a in rows}


def state_of(bill: Bill, shares: Sequence[BillShare]) -> BillState:
    if bill.voided_at is not None:
        return "voided"
    debtors = [s for s in shares if s.debtor_id != bill.creditor_id]
    return "settled" if all(s.status == "paid" for s in debtors) else "open"


def _status(raw: str) -> ShareStatus:
    match raw:
        case "unpaid" | "paid":
            return raw
        case _:
            raise ValueError(f"unknown share status {raw!r}")  # CHECK constraint: unreachable


def _share(bill: Bill, s: BillShare, refs: dict[UUID, UserRef]) -> Share:
    return Share(
        debtor=refs[s.debtor_id],
        units=s.units,
        amount_vnd=s.amount_vnd,
        status=_status(s.status),
        status_set_by=None if s.status_set_by is None else refs[s.status_set_by],
        status_set_at=s.status_set_at,
        is_creditor=s.debtor_id == bill.creditor_id,
    )


def _ordered(bill: Bill, shares: Sequence[BillShare], refs: dict[UUID, UserRef]) -> list[Share]:
    """Creditor's own share first, then debtors by name, then id (stable). Python's code-point
    order, not vi-VN: good enough for a list of a few names; the DB sorts the directory."""
    out = [_share(bill, s, refs) for s in shares]
    return sorted(out, key=lambda s: (not s.is_creditor, s.debtor.display_name, str(s.debtor.id)))


def _summary_fields(
    bill: Bill, shares: Sequence[BillShare], refs: dict[UUID, UserRef], caller_id: UUID
) -> dict[str, object]:
    debtors = [s for s in shares if s.debtor_id != bill.creditor_id]
    mine = next((s for s in shares if s.debtor_id == caller_id), None)
    return {
        "id": bill.id,
        "no": bill.no,
        "title": bill.title,
        "total_vnd": bill.total_vnd,
        "creditor": refs[bill.creditor_id],
        "state": state_of(bill, shares),
        "paid_count": sum(1 for s in debtors if s.status == "paid"),
        "share_count": len(debtors),
        "my_share": None if mine is None else _share(bill, mine, refs),
        "created_at": bill.created_at,
    }


async def view(db: AsyncSession, bill: Bill, caller_id: UUID) -> BillOut:
    shares = await shares_of(db, [bill.id])
    log = list(
        (
            await db.execute(select(BillLog).where(BillLog.bill_id == bill.id).order_by(BillLog.id))
        ).scalars()
    )
    ids: set[UUID] = {bill.creditor_id}
    ids |= {s.debtor_id for s in shares} | {s.status_set_by for s in shares if s.status_set_by}
    ids |= {e.actor_id for e in log} | {e.debtor_id for e in log if e.debtor_id}
    refs = await user_refs(db, ids)
    event = None if bill.event_id is None else await db.get(Event, bill.event_id)
    debtor_paid = any(s.status == "paid" for s in shares if s.debtor_id != bill.creditor_id)
    return BillOut.model_validate(
        _summary_fields(bill, shares, refs, caller_id)
        | {
            "split": bill.split,
            "event": None
            if event is None
            else BillEventRef(id=event.id, title=event.title, starts_at=event.starts_at),
            "creditor_residue_vnd": bill.creditor_residue_vnd,
            "voided_at": bill.voided_at,
            "editable": bill.creditor_id == caller_id
            and bill.voided_at is None
            and not debtor_paid,
            "shares": _ordered(bill, shares, refs),
            "log": [
                BillLogEntry(
                    id=e.id,
                    at=e.at,
                    actor=refs[e.actor_id],
                    kind=e.kind,  # pyright: ignore[reportArgumentType]  # CHECK-constrained text
                    debtor=None if e.debtor_id is None else refs[e.debtor_id],
                    payload=e.payload,
                )
                for e in log
            ],
        }
    )


async def list_page(
    db: AsyncSession, caller_id: UUID, *, include_settled: bool, cursor: str | None, limit: int
) -> tuple[list[BillSummary], str | None]:
    """C8: bills where I'm creditor or debtor, newest first.

    Keyset on ``bills.no``: one global identity sequence, so it is creation order (``created_at``
    is the transaction start and can tie). The cursor is the last ``no`` seen, base64url."""
    mine = or_(
        Bill.creditor_id == caller_id,
        exists().where(BillShare.bill_id == Bill.id, BillShare.debtor_id == caller_id),
    )
    stmt = select(Bill).where(mine)
    if not include_settled:
        unpaid = exists().where(
            BillShare.bill_id == Bill.id,
            BillShare.status == "unpaid",
            BillShare.debtor_id != Bill.creditor_id,
        )
        stmt = stmt.where(and_(Bill.voided_at.is_(None), unpaid))
    if cursor is not None:
        stmt = stmt.where(Bill.no < _decode_cursor(cursor))
    stmt = stmt.order_by(Bill.no.desc()).limit(limit + 1)
    bills = list((await db.execute(stmt)).scalars())
    more = len(bills) > limit
    bills = bills[:limit]
    shares = await shares_of(db, [b.id for b in bills])
    refs = await user_refs(
        db,
        {b.creditor_id for b in bills}
        | {s.debtor_id for s in shares}
        | {s.status_set_by for s in shares if s.status_set_by},
    )
    page = [
        BillSummary.model_validate(
            _summary_fields(b, [s for s in shares if s.bill_id == b.id], refs, caller_id)
        )
        for b in bills
    ]
    last = bills[-1] if bills else None
    return page, (_encode_cursor(last.no) if more and last else None)


def _encode_cursor(no: int) -> str:
    return base64.urlsafe_b64encode(str(no).encode()).decode().rstrip("=")


def _decode_cursor(cursor: str) -> int:
    """422 validation_failed for anything that is not a cursor we issued."""
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode("ascii")
    except (binascii.Error, UnicodeDecodeError) as exc:
        raise ApiError(422, "validation_failed", "Invalid cursor.") from exc
    if not raw.isdigit() or len(raw) > 18:
        raise ApiError(422, "validation_failed", "Invalid cursor.")
    return int(raw)
