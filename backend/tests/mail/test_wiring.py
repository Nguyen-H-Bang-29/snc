"""Sender wiring: misconfiguration fails at startup, never on the first login."""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from snc.mail.deps import get_email_sender
from snc.mail.smtp import SmtpEmailSender
from snc.main import create_app
from tests.conftest import make_settings

DUMMY_DB = "postgresql+psycopg://u:p@127.0.0.1:1/db"  # never connected: no lifespan here


def test_app_holds_a_configured_smtp_sender() -> None:
    app = create_app(make_settings(DUMMY_DB))

    assert isinstance(app.state.email_sender, SmtpEmailSender)


@pytest.mark.parametrize(
    ("override", "match"),
    [
        ({"smtp_url": "http://mail.example.com"}, "SMTP URL"),
        ({"smtp_url": "smtps://h?tls=off"}, "SMTP URL"),
        ({"mail_from": "nobody"}, "mail_from"),
    ],
)
def test_bad_mail_config_fails_at_startup(override: dict[str, object], match: str) -> None:
    with pytest.raises(ValueError, match=match):
        create_app(make_settings(DUMMY_DB, **override))


def test_smtp_url_is_required() -> None:
    with pytest.raises(ValueError, match="smtp_url"):
        make_settings(DUMMY_DB, smtp_url=None)


def test_dependency_is_overridable(app: FastAPI) -> None:
    sentinel = object()
    app.dependency_overrides[get_email_sender] = lambda: sentinel
    try:
        assert app.dependency_overrides[get_email_sender]() is sentinel
    finally:
        app.dependency_overrides.clear()
