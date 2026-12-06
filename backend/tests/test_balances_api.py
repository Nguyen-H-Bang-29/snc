"""getBalances (SPEC §3 C5): unpaid shares on non-voided bills, both ways, oldest first."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from snc.models import Bill, BillShare, User
from snc.settings import SESSION_COOKIE
from tests.factories import make_session, make_user

pytestmark = pytest.mark.db

T0 = datetime(2026, 12, 1, tzinfo=UTC)


async def _bill(
    db: AsyncSession,
    creditor: User,
    shares: dict[User, tuple[int, str]],
    *,
    title: str,
    at: datetime,
    voided: bool = False,
) -> Bill:
    total = sum(a for a, _ in shares.values())
    bill = Bill(
        title=title,
        creditor_id=creditor.id,
        total_vnd=total,
        split="exact",
        created_at=at,
        voided_at=at if voided else None,
    )
    db.add(bill)
    await db.flush()
    db.add_all(
        BillShare(bill_id=bill.id, debtor_id=u.id, units=1, amount_vnd=a, status=s)
        for u, (a, s) in shares.items()
    )
    await db.flush()
    return bill


async def _balances(api: AsyncClient, db: AsyncSession, user: User) -> dict[str, Any]:
    api.cookies.set(SESSION_COOKIE, await make_session(db, user), domain="snc.test")
    resp = await api.get("/api/balances")
    assert resp.status_code == 200, resp.text
    body: dict[str, Any] = resp.json()
    return body


async def test_zeros_without_bills(api: AsyncClient, db: AsyncSession) -> None:
    root = await make_user(db, "u1")
    assert await _balances(api, db, root) == {"owe_vnd": 0, "owed_vnd": 0, "owe": [], "owed": []}


async def test_owe_and_owed_lists(api: AsyncClient, db: AsyncSession) -> None:
    root = await make_user(db, "u1")
    a = await make_user(db, "u2", root)
    b = await make_user(db, "u3", root)
    later = await _bill(
        db, a, {a: (50_000, "paid"), root: (50_000, "unpaid")}, title="sân", at=T0 + timedelta(1)
    )
    first = await _bill(
        db, b, {b: (30_000, "paid"), root: (30_000, "unpaid"), a: (30_000, "unpaid")},
        title="nước", at=T0,
    )  # fmt: skip
    await _bill(db, root, {root: (10_000, "paid"), a: (10_000, "unpaid")}, title="cầu", at=T0)
    await _bill(db, root, {b: (99_000, "paid")}, title="đã trả", at=T0)
    await _bill(db, a, {root: (77_000, "unpaid")}, title="huỷ", at=T0, voided=True)

    body = await _balances(api, db, root)

    assert (body["owe_vnd"], body["owed_vnd"]) == (80_000, 10_000)
    owe: list[dict[str, Any]] = body["owe"]
    assert [(s["bill_id"], s["counterparty"]["id"]) for s in owe] == [
        (str(first.id), str(b.id)),
        (str(later.id), str(a.id)),
    ]
    owed: list[dict[str, Any]] = body["owed"]
    assert [(s["title"], s["counterparty"]["display_name"], s["amount_vnd"]) for s in owed] == [
        ("cầu", "U2", 10_000)
    ]


async def test_needs_a_session(api: AsyncClient) -> None:
    assert (await api.get("/api/balances")).status_code == 401
