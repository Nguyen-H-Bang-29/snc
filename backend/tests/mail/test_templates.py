"""Email copy (Vietnamese, SPEC §1 locale): login code, bill reminder."""

from __future__ import annotations

import pytest

from snc.mail.templates import bill_reminder_email, otp_email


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


def _reminder(**over: str) -> tuple[str, str, str]:
    fields = {"creditor": "Minh", "title": "Cầu lông T7"} | over
    email = bill_reminder_email(
        "an@example.com",
        creditor=fields["creditor"],
        title=fields["title"],
        no=7,
        amount_vnd=1_234_000,
        url="https://snc.sarl/bills/b1",
    )
    return email.subject, email.text, email.html or ""


def test_reminder_says_who_what_how_much_and_where() -> None:
    subject, text, html = _reminder()

    assert subject == "Minh nhờ bạn trả 1.234.000 ₫ (Cầu lông T7)"
    for body in (text, html):
        assert "Minh" in body
        assert "Cầu lông T7" in body
        assert "HĐ #7" in body
        assert "1.234.000 ₫" in body
        assert "https://snc.sarl/bills/b1" in body


def test_reminder_escapes_html_and_keeps_headers_on_one_line() -> None:
    subject, text, html = _reminder(creditor="A\r\nBcc: x@y.z", title="<b>Sân</b>\n" + "x" * 300)

    assert "\n" not in subject
    assert "\r" not in subject
    assert len(subject) <= 200
    assert "<b>Sân</b>" in text
    assert "<b>" not in html
    assert "&lt;b&gt;Sân&lt;/b&gt;" in html
