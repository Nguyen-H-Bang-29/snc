"""Email delivery contract. Every implementation (SMTP, test fakes) must satisfy
``tests/mail/test_contract.py``; callers depend only on this module.

Guarantees an ``EmailSender.send`` implementation makes:

1. **Acceptance.** It returns only after the relay accepted the message for the recipient
   (SMTP: ``250`` after ``DATA``, RFC 5321 §4.1.1.4). It returns the RFC 5322 ``Message-ID``.
2. **One error type.** Every failure is an ``EmailDeliveryError``; transport/library exceptions
   never leak. ``permanent=True`` means retrying the same message cannot succeed (rejected
   recipient, auth/TLS misconfiguration); ``False`` means a later retry may succeed.
3. **Bounded time.** It finishes or raises within its configured timeout * attempts.
4. **No secrets in logs.** Subject and body (which carry OTP codes) are never logged; the
   recipient is logged masked.
5. **Concurrency-safe.** Concurrent ``send`` calls do not share connection state.

Delivery is at-least-once: a transient failure after the relay accepted ``DATA`` but before
the reply arrived can cause a retry to send a duplicate. Harmless for OTP mail (same code).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Protocol

_MAX_SUBJECT: Final = 200
_MAX_ADDRESS: Final = 254  # RFC 5321 §4.5.3.1.3 path limit minus angle brackets


def _reject_line_breaks(name: str, value: str) -> None:
    # Header injection guard: a CR/LF in a header value could append e.g. a Bcc header.
    if "\r" in value or "\n" in value:
        raise ValueError(f"{name} must not contain line breaks")


@dataclass(frozen=True, slots=True)
class OutgoingEmail:
    """A single-recipient transactional message.

    Invariants (checked on construction, so no sender can be handed an unsafe message):
    ``to`` is a bare addr-spec (``local@domain``, no display name); ``to`` and ``subject``
    contain no CR/LF; ``text`` is non-empty. ``html`` is an optional alternative body.
    """

    to: str
    subject: str
    text: str
    html: str | None = None

    def __post_init__(self) -> None:
        _reject_line_breaks("to", self.to)
        _reject_line_breaks("subject", self.subject)
        local, at, domain = self.to.rpartition("@")
        if not at or not local or not domain or any(c.isspace() for c in self.to):
            raise ValueError("to must be a bare address like name@example.com")
        if any(c in self.to for c in "<>,;\"'"):
            raise ValueError("to must be a bare address without display name or list")
        if len(self.to) > _MAX_ADDRESS:
            raise ValueError("to is too long")
        if not self.subject.strip() or len(self.subject) > _MAX_SUBJECT:
            raise ValueError(f"subject must be 1..{_MAX_SUBJECT} characters")
        if not self.text.strip():
            raise ValueError("text body must not be empty")


class EmailDeliveryError(Exception):
    """The message was not accepted. ``permanent`` tells callers whether retrying can help."""

    def __init__(self, message: str, *, permanent: bool) -> None:
        super().__init__(message)
        self.permanent = permanent


class EmailSender(Protocol):
    """Port for sending transactional email (see module docstring for the guarantees)."""

    async def send(self, email: OutgoingEmail) -> str:
        """Deliver ``email`` to the relay; return its Message-ID. Raises EmailDeliveryError."""
        ...


def mask_address(address: str) -> str:
    """``alice@example.com`` → ``a***@example.com``; for logs only."""
    local, _, domain = address.rpartition("@")
    return f"{local[:1]}***@{domain}"
