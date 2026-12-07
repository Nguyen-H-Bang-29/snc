"""One-off bill reminder by email (SPEC v0.20 C6, §4 Bill reminder).

Creditor R (root) with a bank account; debtors A, B. Mail goes to MemoryEmailSender only.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy.ext.asyncio import AsyncSession

from snc.mail.contract import EmailDeliveryError
from snc.mail.deps import get_email_sender
from snc.models import User
from snc.reminders import DailyBudget
from snc.settings import SESSION_COOKIE
from tests.factories import make_session, make_user
from tests.fakes import MemoryEmailSender

BANK = {"bin": "970436", "account_no": "0011001234567", "account_name": "Chủ Nợ"}
NOW = datetime(2026, 12, 7, 3, 0, tzinfo=UTC)


@pytest.fixture
def outbox(app: FastAPI) -> Iterator[MemoryEmailSender]:
    """httpx's ASGITransport returns only after background tasks finish, so the outbox is
    complete right after the request."""
    sender = MemoryEmailSender()
    app.dependency_overrides[get_email_sender] = lambda: sender
    try:
        yield sender
    finally:
        app.dependency_overrides.pop(get_email_sender, None)


@pytest.fixture
async def trio(api: AsyncClient, db: AsyncSession) -> tuple[User, User, User]:
    """(creditor, a, b); the client is signed in as the creditor, who has a bank account."""
    cred = await make_user(db, "u1")
    a, b = await make_user(db, "u2", cred), await make_user(db, "u3", cred)
    cred.display_name = "Minh"
    await db.flush()
    api.cookies.set(SESSION_COOKIE, await make_session(db, cred), domain="snc.test")
    assert (await api.patch("/api/me", json={"bank": BANK})).status_code == 200
    return cred, a, b


def _draft(*users: User, **over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "title": "Cầu lông T7",
        "total_vnd": 90_000,
        "split": "equal",
        "participants": [{"user_id": str(u.id)} for u in users],
    }
    return body | over


def _reminded(resp: Response) -> int:
    n: int = resp.json()["log"][0]["payload"]["reminded"]
    return n


@pytest.mark.db
async def test_remind_emails_each_debtor_once_with_own_amount_and_link(
    api: AsyncClient, trio: tuple[User, User, User], outbox: MemoryEmailSender
) -> None:
    cred, a, b = trio

    resp = await api.post("/api/bills?remind=true", json=_draft(cred, a, b))

    assert resp.status_code == 201
    assert sorted(m.to for m in outbox.outbox) == [a.email, b.email]
    mail = outbox.last_to(a.email)
    assert "Minh" in mail.subject
    assert "30.000" in mail.subject
    assert "Cầu lông T7" in mail.text
    assert f"HĐ #{resp.json()['no']}" in mail.text
    assert f"http://localhost:5173/bills/{resp.json()['id']}" in mail.text
    assert BANK["account_no"] not in mail.text
    assert _reminded(resp) == 2


@pytest.mark.db
async def test_without_the_flag_nothing_is_sent(
    api: AsyncClient, trio: tuple[User, User, User], outbox: MemoryEmailSender
) -> None:
    _, a, b = trio

    plain = await api.post("/api/bills", json=_draft(a, b))
    off = await api.post("/api/bills?remind=false", json=_draft(a, b))

    assert (plain.status_code, off.status_code) == (201, 201)
    assert outbox.outbox == []
    assert (_reminded(plain), _reminded(off)) == (0, 0)


@pytest.mark.db
async def test_zero_shares_and_the_creditor_get_no_mail(
    api: AsyncClient, trio: tuple[User, User, User], outbox: MemoryEmailSender
) -> None:
    cred, a, b = trio
    people = [
        {"user_id": str(cred.id), "amount_vnd": 40_000},
        {"user_id": str(a.id), "amount_vnd": 50_000},
        {"user_id": str(b.id), "amount_vnd": 0},
    ]

    resp = await api.post("/api/bills?remind=true", json=_draft(split="exact", participants=people))

    assert resp.status_code == 201, resp.text
    assert [m.to for m in outbox.outbox] == [a.email]
    assert _reminded(resp) == 1


@pytest.mark.db
async def test_over_the_daily_cap_the_bill_is_created_and_sends_none(
    app: FastAPI, api: AsyncClient, trio: tuple[User, User, User], outbox: MemoryEmailSender
) -> None:
    _, a, b = trio
    app.state.reminder_budget = DailyBudget(3)

    first = await api.post("/api/bills?remind=true", json=_draft(a, b))
    second = await api.post("/api/bills?remind=true", json=_draft(a, b))  # 2 + 2 > 3

    assert (first.status_code, second.status_code) == (201, 201)
    assert (_reminded(first), _reminded(second)) == (2, 0)
    assert len(outbox.outbox) == 2


@pytest.mark.db
async def test_a_failed_send_fails_nothing_and_the_rest_still_go(
    api: AsyncClient, trio: tuple[User, User, User], outbox: MemoryEmailSender
) -> None:
    _, a, b = trio
    outbox.fail_next.append(EmailDeliveryError("relay down", permanent=False))
    outbox.rejected.add(b.email)

    resp = await api.post("/api/bills?remind=true", json=_draft(a, b))

    assert resp.status_code == 201
    assert outbox.outbox == []  # one transient failure, one permanent rejection


@pytest.mark.db
async def test_edit_and_preview_never_send(
    api: AsyncClient, trio: tuple[User, User, User], outbox: MemoryEmailSender
) -> None:
    _, a, b = trio
    bill = (await api.post("/api/bills", json=_draft(a, b))).json()

    edited = await api.put(f"/api/bills/{bill['id']}?remind=true", json=_draft(a, b, title="Mới"))
    preview = await api.post("/api/bills/preview?remind=true", json=_draft(a, b))

    assert (edited.status_code, preview.status_code) == (200, 200)
    assert outbox.outbox == []


def test_budget_is_all_or_nothing_and_rolls_over_24_hours() -> None:
    budget = DailyBudget(5)

    assert budget.take(3, NOW) is True
    assert budget.take(3, NOW + timedelta(hours=1)) is False  # refused, and takes nothing
    assert budget.take(2, NOW + timedelta(hours=2)) is True
    assert budget.take(1, NOW + timedelta(hours=23)) is False
    assert budget.take(3, NOW + timedelta(hours=24)) is True  # the first 3 left the window


def test_budget_zero_cap_sends_nothing_and_zero_mails_always_fit() -> None:
    assert DailyBudget(0).take(1, NOW) is False
    assert DailyBudget(0).take(0, NOW) is True
    with pytest.raises(ValueError, match="cap"):
        DailyBudget(-1)
