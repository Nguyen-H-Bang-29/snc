"""RFC 5545 iCalendar export for one event (B8): DTSTART, and DTEND when the event has an end
time (SPEC v0.22; without one the VEVENT has no duration, RFC 5545 §3.6.1).

Hand-written rather than via a library: one VEVENT with five text properties. What RFC 5545
requires and this module does: CRLF line ends (§3.1), lines folded at 75 octets without splitting
a UTF-8 sequence (§3.1), TEXT escaping of backslash, semicolon, comma and newline (§3.3.11),
UTC date-times in the ``Z`` form (§3.3.5), and UID + DTSTAMP in every VEVENT (§3.6.1).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Final

from snc.models import Event

_FOLD_AT: Final = 75
PRODID: Final = "-//SNC//snc.sarl//VI"


def escape_text(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", "\\n")
    )


def fold(line: str) -> str:
    """Split into ≤ 75-octet chunks; continuation lines start with one space (counted)."""
    out: list[str] = []
    current = ""
    limit = _FOLD_AT
    for ch in line:
        if len((current + ch).encode()) > limit:
            out.append(current)
            current = " " + ch
            limit = _FOLD_AT
        else:
            current += ch
    out.append(current)
    return "\r\n".join(out)


def _utc(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def render(event: Event, *, uid_domain: str, url: str, now: datetime) -> str:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{event.id}@{uid_domain}",
        f"DTSTAMP:{_utc(now)}",
        f"DTSTART:{_utc(event.starts_at)}",
        f"DTEND:{_utc(event.ends_at)}" if event.ends_at is not None else "",
        f"SUMMARY:{escape_text(event.title)}",
        f"LOCATION:{escape_text(event.location)}",
        f"DESCRIPTION:{escape_text(event.notes)}" if event.notes else "",
        f"URL:{url}",
        "STATUS:CANCELLED" if event.cancelled_at is not None else "STATUS:CONFIRMED",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "".join(fold(line) + "\r\n" for line in lines if line)
