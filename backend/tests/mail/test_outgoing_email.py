"""OutgoingEmail invariants: no sender can be handed an unsafe message."""

from __future__ import annotations

import pytest

from snc.mail.contract import OutgoingEmail, mask_address


@pytest.mark.parametrize(
    "to",
    [
        "victim@example.com\r\nBcc: everyone@example.com",
        "victim@example.com\nBcc: x@example.com",
        "no-at-sign",
        "@example.com",
        "user@",
        "two words@example.com",
        "Name <a@example.com>",
        "a@example.com, b@example.com",
        "a@example.com;b@example.com",
        "",
        "a" * 250 + "@example.com",
    ],
)
def test_bad_recipient_rejected(to: str) -> None:
    with pytest.raises(ValueError, match="to"):
        OutgoingEmail(to=to, subject="S", text="T")


@pytest.mark.parametrize("subject", ["Hi\r\nBcc: x@example.com", "Hi\nX: y", "", "   ", "x" * 201])
def test_bad_subject_rejected(subject: str) -> None:
    with pytest.raises(ValueError, match="subject"):
        OutgoingEmail(to="a@example.com", subject=subject, text="T")


def test_empty_body_rejected() -> None:
    with pytest.raises(ValueError, match="body"):
        OutgoingEmail(to="a@example.com", subject="S", text=" \n")


def test_valid_message_is_immutable() -> None:
    email = OutgoingEmail(to="a+tag@sub.example.com", subject="Xin chào", text="T")

    with pytest.raises(AttributeError):
        email.to = "b@example.com"  # type: ignore[misc]  # asserting frozen at runtime


@pytest.mark.parametrize(
    ("address", "masked"),
    [("alice@example.com", "a***@example.com"), ("x@y.vn", "x***@y.vn")],
)
def test_mask_address(address: str, masked: str) -> None:
    assert mask_address(address) == masked
