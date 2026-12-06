"""Home balances (SPEC §3 C5): unpaid shares on non-voided bills, both directions, oldest first.

The creditor's own share is recorded ``paid`` at creation (SPEC §4 *Money*), so it never shows;
the ``debtor <> creditor`` filter only makes that explicit.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from snc.models import Bill, BillShare, User
from snc.tree import active_clause


@dataclass(frozen=True, slots=True)
class Open:
    bill_id: UUID
    bill_no: int
    title: str
    counterparty_id: UUID
    counterparty_name: str
    counterparty_active: bool
    amount_vnd: int
    created_at: datetime


async def _open(db: AsyncSession, user_id: UUID, *, i_owe: bool) -> list[Open]:
    other = aliased(User)
    mine, theirs = (
        (BillShare.debtor_id, Bill.creditor_id)
        if i_owe
        else (Bill.creditor_id, BillShare.debtor_id)
    )
    rows = await db.execute(
        select(
            Bill.id,
            Bill.no,
            Bill.title,
            other.id,
            other.display_name,
            active_clause(other),
            BillShare.amount_vnd,
            Bill.created_at,
        )
        .join(BillShare, BillShare.bill_id == Bill.id)
        .join(other, other.id == theirs)
        .where(
            mine == user_id,
            BillShare.status == "unpaid",
            Bill.voided_at.is_(None),
            BillShare.debtor_id != Bill.creditor_id,
        )
        .order_by(Bill.created_at, Bill.no, other.display_name)
    )
    return [Open(*row) for row in rows]


async def for_user(db: AsyncSession, user_id: UUID) -> tuple[list[Open], list[Open]]:
    """(owe, owed). Sums are exact integer VND (SPEC §4 Money)."""
    return await _open(db, user_id, i_owe=True), await _open(db, user_id, i_owe=False)
