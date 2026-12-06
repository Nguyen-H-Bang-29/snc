"""Wiring: build the configured sender once per app; inject it per request."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from snc.mail.contract import EmailSender
from snc.mail.health import RelayHealth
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


def get_relay_health(request: Request) -> RelayHealth:
    health: RelayHealth = request.app.state.relay_health
    return health


def get_background_sessions(request: Request) -> async_sessionmaker[AsyncSession]:
    """Sessions for work that runs after the response (the request's own session is closed by
    then). Tests override it to join their rolled-back connection."""
    factory: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    return factory


Mailer = Annotated[EmailSender, Depends(get_email_sender)]
Relay = Annotated[RelayHealth, Depends(get_relay_health)]
BackgroundSessions = Annotated[async_sessionmaker[AsyncSession], Depends(get_background_sessions)]
