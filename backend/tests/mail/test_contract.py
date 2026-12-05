"""The EmailSender contract (snc/mail/contract.py), run against every implementation."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import pytest

from snc.mail.contract import EmailDeliveryError, EmailSender, OutgoingEmail
from snc.mail.smtp import SmtpConfig, SmtpEmailSender
from tests.fakes import MemoryEmailSender
from tests.mail.smtp_server import smtp_server


@dataclass(frozen=True, slots=True)
class Delivered:
    to: str
    subject: str
    text: str
    html: str | None


@dataclass
class Harness:
    sender: EmailSender
    inbox: Callable[[], list[Delivered]]
    reject: Callable[[str], None]


def _memory() -> Iterator[Harness]:
    fake = MemoryEmailSender()
    yield Harness(
        sender=fake,
        inbox=lambda: [Delivered(e.to, e.subject, e.text, e.html) for e in fake.outbox],
        reject=fake.rejected.add,
    )


def _crlf_to_lf(body: str) -> str:
    # Mail is CRLF on the wire (RFC 5322 §2.1); clients present it with native line endings.
    return body.replace("\r\n", "\n")


def _smtp() -> Iterator[Harness]:
    with smtp_server() as (handler, port):
        sender = SmtpEmailSender(
            SmtpConfig(host="127.0.0.1", port=port, tls="none"),
            mail_from="SNC <no-reply@snc.test>",
            timeout=5.0,
        )

        def inbox() -> list[Delivered]:
            out: list[Delivered] = []
            for r in handler.received:
                msg = r.message
                text_part = msg.get_body(preferencelist=("plain",))
                html_part = msg.get_body(preferencelist=("html",))
                out.append(
                    Delivered(
                        to=str(msg["To"]),
                        subject=str(msg["Subject"]),
                        text=_crlf_to_lf(str(text_part.get_content())) if text_part else "",  # pyright: ignore[reportUnknownMemberType]
                        html=_crlf_to_lf(str(html_part.get_content())) if html_part else None,  # pyright: ignore[reportUnknownMemberType]
                    )
                )
            return out

        yield Harness(sender=sender, inbox=inbox, reject=handler.rejected.add)


@pytest.fixture(params=["memory", "smtp"])
def harness(request: pytest.FixtureRequest) -> Iterator[Harness]:
    factory = {"memory": _memory, "smtp": _smtp}[str(request.param)]
    yield from factory()


VIETNAMESE = OutgoingEmail(
    to="an.nguyen@example.com",
    subject="123456 là mã đăng nhập SNC của bạn",
    text="Mã đăng nhập: 123456\nHiệu lực 10 phút. Đừng chia sẻ mã này.\n",
    html="<p>Mã đăng nhập: <b>123456</b></p>\n",
)


async def test_delivers_exactly_one_message_with_content_intact(harness: Harness) -> None:
    await harness.sender.send(VIETNAMESE)

    inbox = harness.inbox()
    assert len(inbox) == 1
    got = inbox[0]
    assert got.to == VIETNAMESE.to
    assert got.subject == VIETNAMESE.subject
    assert got.text == VIETNAMESE.text
    assert got.html == VIETNAMESE.html


async def test_text_only_message_has_no_html(harness: Harness) -> None:
    await harness.sender.send(OutgoingEmail(to="a@example.com", subject="Hi", text="Body\n"))

    assert harness.inbox()[0].html is None


async def test_returns_unique_message_ids(harness: Harness) -> None:
    ids = [await harness.sender.send(VIETNAMESE) for _ in range(3)]

    assert all(ids)
    assert len(set(ids)) == 3


async def test_concurrent_sends_all_arrive(harness: Harness) -> None:
    emails = [
        OutgoingEmail(to=f"user{i}@example.com", subject=f"S{i}", text=f"T{i}\n") for i in range(8)
    ]

    await asyncio.gather(*(harness.sender.send(e) for e in emails))

    assert sorted(d.to for d in harness.inbox()) == sorted(e.to for e in emails)


async def test_rejected_recipient_is_permanent_and_not_delivered(harness: Harness) -> None:
    harness.reject("ghost@example.com")

    with pytest.raises(EmailDeliveryError) as exc:
        await harness.sender.send(OutgoingEmail(to="ghost@example.com", subject="S", text="T"))

    assert exc.value.permanent is True
    assert harness.inbox() == []


async def test_rejection_does_not_affect_other_recipients(harness: Harness) -> None:
    harness.reject("ghost@example.com")
    with pytest.raises(EmailDeliveryError):
        await harness.sender.send(OutgoingEmail(to="ghost@example.com", subject="S", text="T"))

    await harness.sender.send(OutgoingEmail(to="ok@example.com", subject="S", text="T"))

    assert [d.to for d in harness.inbox()] == ["ok@example.com"]
