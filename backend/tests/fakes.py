"""In-memory EmailSender for endpoint tests. It is held to the same contract suite as the SMTP
sender (tests/mail/test_contract.py), so tests that use it exercise realistic behaviour."""

from __future__ import annotations

import asyncio
import itertools
from collections.abc import Sequence
from dataclasses import dataclass, field

from snc.mail.contract import EmailDeliveryError, OutgoingEmail


@dataclass
class MemoryEmailSender:
    """Records accepted messages in ``outbox``.

    ``rejected``: recipients refused permanently (like SMTP 550).
    ``fail_next``: errors raised by the next N sends, in order (simulates outages).
    """

    outbox: list[OutgoingEmail] = field(default_factory=list[OutgoingEmail])
    rejected: set[str] = field(default_factory=set[str])
    fail_next: list[EmailDeliveryError] = field(default_factory=list[EmailDeliveryError])
    _ids: itertools.count[int] = field(default_factory=itertools.count)

    async def send(self, email: OutgoingEmail) -> str:
        await asyncio.sleep(0)  # yield like real I/O, so concurrency bugs surface in tests
        if self.fail_next:
            raise self.fail_next.pop(0)
        if email.to.lower() in {r.lower() for r in self.rejected}:
            raise EmailDeliveryError("recipient rejected", permanent=True)
        self.outbox.append(email)
        return f"<{next(self._ids)}@memory.invalid>"

    def last_to(self, address: str) -> OutgoingEmail:
        """Most recent message to ``address``; AssertionError if none."""
        for email in reversed(self.outbox):
            if email.to == address:
                return email
        raise AssertionError(f"no email sent to {address}")


class RecordingPurger:
    """media.Purger that remembers what it was asked to purge."""

    def __init__(self) -> None:
        self.purged: list[str] = []

    async def purge(self, urls: Sequence[str]) -> None:
        self.purged.extend(urls)
