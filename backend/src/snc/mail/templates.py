"""Transactional email copy (Vietnamese, SPEC §1)."""

from __future__ import annotations

import re
from typing import Final

from snc.mail.contract import OutgoingEmail

_OTP_RE: Final = re.compile(r"[0-9]{6}")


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
