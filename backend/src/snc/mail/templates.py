"""Transactional email copy (Vietnamese, SPEC §1)."""

from __future__ import annotations

import re
from html import escape
from typing import Final

from snc.mail.contract import OutgoingEmail

_OTP_RE: Final = re.compile(r"[0-9]{6}")
_MAX_SUBJECT: Final = 200  # OutgoingEmail's limit


def otp_email(to: str, code: str, *, ttl_minutes: int) -> OutgoingEmail:
    """Login-code email (SPEC §4 *OTP*).

    The code leads the subject so it is readable from the phone's notification without opening
    the mail (fewer taps, SPEC §1). Trade-off: it is also visible on a locked screen — accepted,
    since the code is single-use, short-lived and attempt-limited.
    """
    if not _OTP_RE.fullmatch(code):
        raise ValueError("code must be exactly 6 digits")
    validity = f"{ttl_minutes} phút"
    text = (
        f"Mã đăng nhập SNC của bạn là: {code}\n"
        "\n"
        f"Mã có hiệu lực trong {validity} và chỉ dùng được một lần.\n"
        "Đừng chia sẻ mã này với bất kỳ ai.\n"
        "\n"
        "Nếu bạn không yêu cầu mã này, hãy bỏ qua email này.\n"
    )
    # Every interpolated value is a validated digit string or int, so no HTML escaping is needed.
    html = (
        '<div style="font-family:sans-serif;font-size:16px;line-height:1.5">'
        "<p>Mã đăng nhập SNC của bạn là:</p>"
        f'<p style="font-size:32px;font-weight:bold;letter-spacing:6px">{code}</p>'
        f"<p>Mã có hiệu lực trong {validity} và chỉ dùng được một lần.<br>"
        "Đừng chia sẻ mã này với bất kỳ ai.</p>"
        '<p style="color:#666">Nếu bạn không yêu cầu mã này, hãy bỏ qua email này.</p>'
        "</div>"
    )
    return OutgoingEmail(to=to, subject=f"{code} là mã đăng nhập SNC của bạn", text=text, html=html)


def _one_line(value: str) -> str:
    """Member-typed text for a header: whitespace runs (CR/LF included) become one space."""
    return " ".join(value.split())


def _vnd(amount_vnd: int) -> str:
    """Integer VND the way the app shows it: 1.234.000 ₫."""
    return f"{amount_vnd:,}".replace(",", ".") + " ₫"


def bill_reminder_email(
    to: str, *, creditor: str, title: str, no: int, amount_vnd: int, url: str
) -> OutgoingEmail:
    """One-off bill reminder (SPEC v0.20 C6): who asks, what for, the recipient's own amount and
    the link to the bill page, where the QR is. No payment details in the mail itself.

    ``creditor`` and ``title`` are member-typed: flattened to one line for the subject (header
    injection) and escaped in the HTML body.
    """
    who, what, amount = _one_line(creditor), _one_line(title), _vnd(amount_vnd)
    subject = f"{who} nhờ bạn trả {amount} ({what})"
    if len(subject) > _MAX_SUBJECT:
        subject = subject[: _MAX_SUBJECT - 2] + "…)"
    text = (
        f"{who} đã tạo hoá đơn “{title}” (HĐ #{no}) và nhờ bạn trả {amount}.\n"
        "\n"
        "Mở hoá đơn để quét mã và trả:\n"
        f"{url}\n"
        "\n"
        "Trả xong, hãy bấm “Đã trả” trong hoá đơn. Email này chỉ gửi một lần.\n"
    )
    html = (
        '<div style="font-family:sans-serif;font-size:16px;line-height:1.5">'
        f"<p>{escape(who)} đã tạo hoá đơn “{escape(title)}” (HĐ #{no}) và nhờ bạn trả:</p>"
        f'<p style="font-size:28px;font-weight:bold">{amount}</p>'
        f'<p><a href="{escape(url)}">Mở hoá đơn để quét mã và trả</a><br>{escape(url)}</p>'
        '<p style="color:#666">Trả xong, hãy bấm “Đã trả” trong hoá đơn. '
        "Email này chỉ gửi một lần.</p>"
        "</div>"
    )
    return OutgoingEmail(to=to, subject=subject, text=text, html=html)
