"""Write side of bills (SPEC §3 C1-C3, C7; §4 *Money*, *Payment status*, *History*, *VietQR*).

Locking: bill mutations take the bill row lock (``FOR UPDATE``), so a replace and a status change
on one bill serialise and "no debtor share is paid" can't be raced. Creation takes the creditor's
user row lock, the same one ``pay_methods`` takes before removing a method (the §4 invariant).

DB-dependent draft rules (participants are active members, event exists) are 422
``validation_failed`` like the shape rules (SPEC §6).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from snc import banks, bill_views, isolation, pay_methods, split, vietqr
from snc.errors import ApiError
from snc.models import Bill, BillLog, BillShare, Event, User
from snc.reminders import DailyBudget, Owed
from snc.schemas.bills import BillDraft, BillVoid, ShareStatus
from snc.tree import active_clause


@dataclass(frozen=True, slots=True)
class Computed:
    """One row per participant, in draft order."""

    user_id: UUID
    units: int
    amount_vnd: int
    is_creditor: bool


@dataclass(frozen=True, slots=True)
class Plan:
    shares: tuple[Computed, ...]
    residue: int


def _invalid(detail: str) -> ApiError:
    return ApiError(422, "validation_failed", detail)


def compute(draft: BillDraft, creditor_id: UUID) -> Plan:
    """Pure: the split for a draft whose shape is already valid (BillDraft validators)."""
    ps = draft.participants
    if draft.split == "exact":
        amounts = tuple(p.amount_vnd or 0 for p in ps)  # validator: all set, Σ = total
        residue = 0
    else:
        if any(p.amount_vnd is not None for p in ps):
            raise _invalid("amount_vnd is only for split = exact")
        s = split.equal(draft.total_vnd, [p.units for p in ps])
        amounts, residue = s.amounts, s.residue
    return Plan(
        shares=tuple(
            Computed(p.user_id, p.units, a, p.user_id == creditor_id)
            for p, a in zip(ps, amounts, strict=True)
        ),
        residue=residue,
    )


async def _check_refs(db: AsyncSession, caller: isolation.Caller, draft: BillDraft) -> None:
    """Body ids: participants active and, like the event, in the caller's group (another group's
    ids fail exactly like unknown ones)."""
    ids = {p.user_id for p in draft.participants}
    known = select(User.id).where(User.id.in_(ids), active_clause(User), isolation.users_in(caller))
    if ids - set((await db.execute(known)).scalars()):
        raise _invalid("every participant must be an active member")
    if draft.event_id is not None:
        event = select(Event.id).where(Event.id == draft.event_id, isolation.events_in(caller))
        if (await db.execute(event)).first() is None:
            raise _invalid("event_id does not exist")


async def preview(db: AsyncSession, caller: isolation.Caller, draft: BillDraft) -> Plan:
    await _check_refs(db, caller, draft)
    return compute(draft, caller.user_id)


def _snapshot(draft: BillDraft) -> dict[str, Any]:  # Any: JSON document for bill_log.payload
    return draft.model_dump(mode="json")


def _write_shares(bill: Bill, plan: Plan, now: datetime) -> list[BillShare]:
    return [
        BillShare(
            bill_id=bill.id,
            debtor_id=c.user_id,
            units=c.units,
            amount_vnd=c.amount_vnd,
            status="paid" if c.is_creditor else "unpaid",
            status_set_by=bill.creditor_id if c.is_creditor else None,
            status_set_at=now if c.is_creditor else None,
        )
        for c in plan.shares
    ]


@dataclass(frozen=True, slots=True)
class Created:
    bill: Bill
    remind: tuple[Owed, ...]
    """Debtors to email (SPEC v0.20 C6); empty unless asked for and within the daily cap."""


def _to_remind(plan: Plan, reminders: DailyBudget | None, now: datetime) -> tuple[Owed, ...]:
    """Every debtor with something to pay, or nobody if the whole bill does not fit the cap."""
    if reminders is None:
        return ()
    owed = tuple(
        Owed(c.user_id, c.amount_vnd) for c in plan.shares if not c.is_creditor and c.amount_vnd > 0
    )
    return owed if reminders.take(len(owed), now) else ()


async def create(
    db: AsyncSession,
    caller: isolation.Caller,
    draft: BillDraft,
    *,
    reminders: DailyBudget | None = None,
) -> Created:
    """C1. ``reminders`` is the deployment's budget when the creditor ticked the reminder box;
    the caller sends the mails after COMMIT."""
    creditor_id = caller.user_id
    creditor = await pay_methods.lock_user(db, creditor_id)
    if not pay_methods.has_method(creditor):
        raise ApiError(409, "creditor_no_payment", "Add a bank account or a QR image first.")
    plan = await preview(db, caller, draft)
    bill = Bill(
        title=draft.title,
        event_id=draft.event_id,
        creditor_id=creditor_id,
        total_vnd=draft.total_vnd,
        split=draft.split,
        creditor_residue_vnd=plan.residue,
    )
    db.add(bill)
    await db.flush()
    now = datetime.now(UTC)
    remind = _to_remind(plan, reminders, now)
    db.add_all(_write_shares(bill, plan, now))
    payload = {"draft": _snapshot(draft), "reminded": len(remind)}
    db.add(BillLog(bill_id=bill.id, actor_id=creditor_id, kind="created", payload=payload))
    await db.flush()
    return Created(bill, remind)


async def _own_open(db: AsyncSession, caller: isolation.Caller, bill_id: UUID) -> Bill:
    bill = await isolation.bill(db, caller, bill_id, lock=True)
    if bill.creditor_id != caller.user_id:
        raise ApiError(403, "forbidden", "Only the creditor can change this bill.")
    if bill.voided_at is not None:
        raise ApiError(409, "bill_voided")
    return bill


async def _last_draft(db: AsyncSession, bill_id: UUID) -> dict[str, Any]:  # Any: JSON
    """The draft in force: the latest created.draft / edited.after (exact, order included)."""
    entry = (
        await db.execute(
            select(BillLog)
            .where(BillLog.bill_id == bill_id, BillLog.kind.in_(["created", "edited"]))
            .order_by(BillLog.id.desc())
            .limit(1)
        )
    ).scalar_one()
    key = "draft" if entry.kind == "created" else "after"
    doc: dict[str, Any] = entry.payload[key]
    return doc


async def replace(
    db: AsyncSession, caller: isolation.Caller, bill_id: UUID, draft: BillDraft
) -> Bill:
    caller_id = caller.user_id
    bill = await _own_open(db, caller, bill_id)
    if draft.event_id != bill.event_id:
        raise _invalid("event_id cannot change")
    shares = await bill_views.shares_of(db, [bill.id])
    if any(s.status == "paid" and s.debtor_id != bill.creditor_id for s in shares):
        raise ApiError(409, "bill_locked", "A share is already paid; void and recreate instead.")
    plan = await preview(db, caller, draft)
    before = await _last_draft(db, bill.id)
    for s in shares:
        await db.delete(s)
    await db.flush()
    bill.title = draft.title
    bill.total_vnd = draft.total_vnd
    bill.split = draft.split
    bill.creditor_residue_vnd = plan.residue
    db.add_all(_write_shares(bill, plan, datetime.now(UTC)))
    db.add(BillLog(bill_id=bill.id, actor_id=caller_id, kind="edited",
                   payload={"before": before, "after": _snapshot(draft)}))  # fmt: skip
    await db.flush()
    return bill


async def void(db: AsyncSession, caller: isolation.Caller, bill_id: UUID, body: BillVoid) -> Bill:
    caller_id = caller.user_id
    bill = await _own_open(db, caller, bill_id)
    bill.voided_at = datetime.now(UTC)
    db.add(BillLog(bill_id=bill.id, actor_id=caller_id, kind="voided",
                   payload={"reason": body.reason}))  # fmt: skip
    await db.flush()
    return bill


async def _party_share(db: AsyncSession, caller_id: UUID, bill: Bill, debtor_id: UUID) -> BillShare:
    share = await db.get(BillShare, (bill.id, debtor_id))
    if share is None:
        raise ApiError(404, "not_found")
    if caller_id not in {debtor_id, bill.creditor_id}:
        raise ApiError(403, "not_share_party", "Only the debtor or the creditor can do this.")
    if debtor_id == bill.creditor_id:
        raise ApiError(409, "creditor_share_immutable")
    if bill.voided_at is not None:
        raise ApiError(409, "bill_voided")
    return share


async def set_status(
    db: AsyncSession, caller: isolation.Caller, bill_id: UUID, debtor_id: UUID, status: ShareStatus
) -> Bill:
    caller_id = caller.user_id
    bill = await isolation.bill(db, caller, bill_id, lock=True)
    share = await _party_share(db, caller_id, bill, debtor_id)
    if share.status == status:
        return bill  # no-op, not logged
    if (
        status == "unpaid"
        and bill_views.state_of(bill, await bill_views.shares_of(db, [bill.id])) == "settled"
    ):
        # Reopening a settled bill: §4 invariant (creditor of an open bill has a payment method).
        # Lock order bill → user; create takes only the user lock, so no cycle.
        creditor = await pay_methods.lock_user(db, bill.creditor_id)
        if not pay_methods.has_method(creditor):
            raise ApiError(409, "creditor_no_payment", "The creditor has no payment method.")
    share.status = status
    share.status_set_by = caller_id
    share.status_set_at = datetime.now(UTC)
    db.add(BillLog(bill_id=bill.id, actor_id=caller_id, debtor_id=debtor_id,
                   kind="share_paid" if status == "paid" else "share_unpaid"))  # fmt: skip
    await db.flush()
    return bill


@dataclass(frozen=True, slots=True)
class Payment:
    amount_vnd: int
    memo: str
    creditor: User
    bank: banks.BankEntry | None  # None → image method
    payload: str | None


async def payment(
    db: AsyncSession, caller: isolation.Caller, bill_id: UUID, debtor_id: UUID
) -> Payment:
    bill = await isolation.bill(db, caller, bill_id)
    share = await _party_share(db, caller.user_id, bill, debtor_id)
    creditor = await db.get(User, bill.creditor_id)
    debtor = await db.get(User, debtor_id)
    if creditor is None or debtor is None:
        raise ApiError(404, "not_found")
    memo = vietqr.memo(bill.no, debtor.display_name)
    bank = None if creditor.bank_bin is None else banks.by_bin().get(creditor.bank_bin)
    if bank is not None and creditor.bank_account_no is not None:
        payload = vietqr.payload(
            bin_=bank.bin,
            account_no=creditor.bank_account_no,
            amount_vnd=share.amount_vnd,
            purpose=memo,
        )
        return Payment(share.amount_vnd, memo, creditor, bank, payload)
    if creditor.pay_qr_key is None:
        # Settled bill whose creditor removed every method since (§4 covers open bills only).
        raise ApiError(409, "creditor_no_payment", "The creditor has no payment method.")
    return Payment(share.amount_vnd, memo, creditor, None, None)
