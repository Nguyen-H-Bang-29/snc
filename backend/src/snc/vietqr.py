"""VietQR payload (SPEC §4 *VietQR*).

EMVCo QR Code Specification for Payment Systems, Merchant-Presented Mode v1.1 (QRCPS-MPM), with the
NAPAS VietQR profile.

Each data object is TLV: 2-digit ID, 2-digit length, value. Tag 38 (merchant account information)
nests: 00 GUID ``A000000727`` (NAPAS), 01 beneficiary (00 BIN, 01 account), 02 service ``QRIBFTTA``
(transfer to account). Tag 63 is CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF, no reflection, no
xor-out) over the whole string including "6304", as 4 upper-case hex digits; ``binascii.crc_hqx``
with init 0xFFFF is exactly that algorithm (check value of "123456789" = 0x29B1).

Real banking apps are the acceptance test (NEXT_ITERATION: scan with 3 banks); unit tests pin the
structure, the CRC and the memo rule.
"""

from __future__ import annotations

import binascii
from typing import Final

from snc.textfold import ascii_upper

GUID_NAPAS: Final = "A000000727"
SERVICE_TO_ACCOUNT: Final = "QRIBFTTA"
CURRENCY_VND: Final = "704"
COUNTRY: Final = "VN"
MEMO_MAX: Final = 25


def tlv(tag: str, value: str) -> str:
    if len(tag) != 2 or not tag.isdigit():
        raise ValueError(f"bad tag {tag!r}")
    if not value.isascii() or not 0 < len(value) <= 99:
        raise ValueError(f"tag {tag}: value must be 1..99 ASCII characters")
    return f"{tag}{len(value):02d}{value}"


def crc16(data: str) -> str:
    return f"{binascii.crc_hqx(data.encode('ascii'), 0xFFFF):04X}"


def memo(bill_no: int, debtor_name: str) -> str:
    """``SNC B<no> <NAME>``, cut to 25 characters with no trailing space; the name part is dropped
    when it folds to nothing (e.g. an emoji-only name)."""
    head = f"SNC B{bill_no}"
    name = ascii_upper(debtor_name)
    full = f"{head} {name}" if name else head
    return full[:MEMO_MAX].rstrip()


def payload(*, bin_: str, account_no: str, amount_vnd: int, purpose: str) -> str:
    """VietQR with purpose, ready to render as a QR code: dynamic (01 = 12) with tag 54 when there
    is an amount; static (01 = 11, payer types the amount) for a 0 ₫ share."""
    if amount_vnd < 0:
        raise ValueError("amount must not be negative")
    beneficiary = tlv("00", bin_) + tlv("01", account_no)
    account = tlv("00", GUID_NAPAS) + tlv("01", beneficiary) + tlv("02", SERVICE_TO_ACCOUNT)
    body = (
        tlv("00", "01")
        + tlv("01", "12" if amount_vnd else "11")
        + tlv("38", account)
        + tlv("53", CURRENCY_VND)
        + (tlv("54", str(amount_vnd)) if amount_vnd else "")
        + tlv("58", COUNTRY)
        + tlv("62", tlv("08", purpose))
        + "6304"
    )
    return body + crc16(body)
