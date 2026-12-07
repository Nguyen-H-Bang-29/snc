"""One-off bill reminder emails (SPEC v0.20 C6, §4 *Bill reminder*).

``POST /bills?remind=true`` mails each debtor once, when the bill is created. Nothing here is
scheduled or repeated. ``DailyBudget`` protects the relay quota that login codes depend on: it is
in process like ``snc.ratelimit`` (SPEC §1/§7 run one API process; a restart only hands out a
fresh day's cap).
"""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated, Final
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from snc.mail.contract import EmailDeliveryError, EmailSender, OutgoingEmail, mask_address
from snc.mail.templates import bill_reminder_email
from snc.models import Bill, User

log = logging.getLogger(__name__)

WINDOW: Final = timedelta(hours=24)


class DailyBudget:
    """At most ``cap`` reminder emails per rolling 24 h for the whole deployment, all or nothing
    per bill. Not locked: callers run on one event loop and no method awaits."""

    def __init__(self, cap: int, window: timedelta = WINDOW) -> None:
        if cap < 0 or window <= timedelta(0):
            raise ValueError("cap >= 0 and a positive window required")
        self._cap = cap
        self._window = window
        self._taken: deque[tuple[datetime, int]] = deque()

    @property
    def cap(self) -> int:
        return self._cap

    def take(self, n: int, now: datetime) -> bool:
        """Reserve ``n`` emails; False (and nothing reserved) if they do not all fit."""
        while self._taken and self._taken[0][0] <= now - self._window:
            self._taken.popleft()
        if sum(count for _, count in self._taken) + n > self._cap:
            return False
        if n > 0:
            self._taken.append((now, n))
        return True


def _budget(request: Request) -> DailyBudget:
    budget: DailyBudget = request.app.state.reminder_budget
    return budget


ReminderBudget = Annotated[DailyBudget, Depends(_budget)]


@dataclass(frozen=True, slots=True)
class Owed:
    """One debtor to remind and their own amount (integer VND)."""

    user_id: UUID
    amount_vnd: int


async def compose(
    db: AsyncSession, bill: Bill, owed: Sequence[Owed], *, base_url: str
) -> list[OutgoingEmail]:
    """One email per debtor, in ``owed`` order. Reads names and addresses only; the mail carries
    no payment details, just the link to the bill page."""
    ids = [o.user_id for o in owed] + [bill.creditor_id]
    rows = await db.execute(select(User.id, User.display_name, User.email).where(User.id.in_(ids)))
    people = {row.id: row for row in rows}
    url = f"{base_url.rstrip('/')}/bills/{bill.id}"
    return [
        bill_reminder_email(
            people[o.user_id].email,
            creditor=people[bill.creditor_id].display_name,
            title=bill.title,
            no=bill.no,
            amount_vnd=o.amount_vnd,
            url=url,
        )
        for o in owed
    ]


async def deliver(emails: Sequence[OutgoingEmail], sender: EmailSender) -> None:
    """Background send, best effort; never raises (nobody is waiting for it). A failure is logged
    with a masked address and the remaining mails still go."""
    for email in emails:
        try:
            await sender.send(email)
        except EmailDeliveryError as exc:
            kind = "rejected" if exc.permanent else "not delivered"
            log.warning("bill reminder to %s %s: %s", mask_address(email.to), kind, exc)
