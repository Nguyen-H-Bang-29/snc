"""Wiring: build the configured sender once per app; inject it per request."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from snc.errors import EMAIL_RETRY_AFTER_SECONDS, ApiError
from snc.mail.contract import EmailDeliveryError, EmailSender
from snc.mail.smtp import SmtpConfig, SmtpEmailSender
from snc.settings import Settings


def build_email_sender(settings: Settings) -> EmailSender:
    """Validate SMTP settings and build the sender. Pure (no network), so a bad URL or
    From address fails at startup rather than on the first login attempt."""
    return SmtpEmailSender(
        SmtpConfig.from_url(settings.smtp_url.get_secret_value()),
        mail_from=settings.mail_from,
        timeout=settings.smtp_timeout_seconds,
        attempts=settings.smtp_attempts,
    )


def get_email_sender(request: Request) -> EmailSender:
    """Override in tests: ``app.dependency_overrides[get_email_sender] = lambda: fake``."""
    sender: EmailSender = request.app.state.email_sender
    return sender


Mailer = Annotated[EmailSender, Depends(get_email_sender)]


def delivery_problem(exc: EmailDeliveryError) -> ApiError | None:
    """SPEC §4 OTP delivery rule: a transient relay failure becomes 503 ``email_unavailable``
    (the caller must not keep the OTP row, so the send budget is not consumed); a permanent
    rejection returns ``None`` and the caller answers 204 as usual, so it cannot reveal
    whether an address has an account."""
    if exc.permanent:
        return None
    return ApiError(
        503,
        "email_unavailable",
        "Email delivery is temporarily unavailable.",
        headers={"Retry-After": str(EMAIL_RETRY_AFTER_SECONDS)},
    )
