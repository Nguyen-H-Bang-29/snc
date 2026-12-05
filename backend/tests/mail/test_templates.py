"""OTP email copy (Vietnamese, SPEC §1 locale)."""

from __future__ import annotations

import pytest

from snc.mail.templates import otp_email


def test_code_leads_the_subject_for_notification_previews() -> None:
    email = otp_email("an@example.com", "048213", ttl_minutes=10)

    assert email.subject.startswith("048213 ")
    assert "SNC" in email.subject


def test_body_has_code_validity_and_warning() -> None:
    email = otp_email("an@example.com", "048213", ttl_minutes=10)

    for body in (email.text, email.html or ""):
        assert "048213" in body
        assert "10 phút" in body
        assert "Đừng chia sẻ" in body


def test_addressed_to_recipient() -> None:
    assert otp_email("an@example.com", "048213", ttl_minutes=10).to == "an@example.com"


@pytest.mark.parametrize("code", ["12345", "1234567", "12a456", "<b>12</b>"])
def test_rejects_malformed_code(code: str) -> None:
    with pytest.raises(ValueError, match="code"):
        otp_email("an@example.com", code, ttl_minutes=10)
