"""SMTP-specific behaviour beyond the shared contract: config/TLS policy, wire format,
retry classification, time bounds, log hygiene."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Iterator

import pytest

from snc.mail.contract import EmailDeliveryError, OutgoingEmail
from snc.mail.smtp import SmtpConfig, SmtpEmailSender
from tests.mail.smtp_server import RecordingHandler, free_port, smtp_server

OTP = OutgoingEmail(
    to="an@example.com",
    subject="482915 là mã đăng nhập SNC của bạn",
    text="Mã: 482915\n",
    html="<p>482915</p>",
)


class Sleeps:
    """Injected sleep that records requested delays instead of waiting."""

    def __init__(self) -> None:
        self.calls: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)


@pytest.fixture
def server() -> Iterator[tuple[RecordingHandler, int]]:
    with smtp_server() as s:
        yield s


def _sender(port: int, sleeps: Sleeps | None = None, **kw: float | int) -> SmtpEmailSender:
    return SmtpEmailSender(
        SmtpConfig(host="127.0.0.1", port=port, tls="none"),
        mail_from="SNC <no-reply@snc.test>",
        sleep=sleeps or Sleeps(),
        **kw,  # pyright: ignore[reportArgumentType]
    )


# ---------------------------------------------------------------- config / TLS policy
class TestSmtpConfigFromUrl:
    def test_smtps_is_implicit_tls_on_465(self) -> None:
        cfg = SmtpConfig.from_url("smtps://user:pa%40ss@smtp.example.com")

        assert (cfg.host, cfg.port, cfg.tls) == ("smtp.example.com", 465, "implicit")
        assert (cfg.username, cfg.password) == ("user", "pa@ss")

    def test_smtp_to_remote_host_requires_starttls_on_587(self) -> None:
        cfg = SmtpConfig.from_url("smtp://user:pw@smtp.example.com")

        assert (cfg.port, cfg.tls) == (587, "starttls")

    @pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "[::1]"])
    def test_smtp_to_loopback_may_be_plaintext(self, host: str) -> None:
        cfg = SmtpConfig.from_url(f"smtp://{host}:1025")

        assert (cfg.port, cfg.tls) == (1025, "none")

    def test_plaintext_to_remote_needs_explicit_opt_out(self) -> None:
        cfg = SmtpConfig.from_url("smtp://mailpit:1025?tls=off")

        assert cfg.tls == "none"

    @pytest.mark.parametrize(
        "url",
        [
            "",
            "http://smtp.example.com",
            "smtp://",
            "smtp://host:notaport",
            "smtps://host?tls=off",
            "smtp://host?tls=maybe",
        ],
    )
    def test_invalid_urls_rejected(self, url: str) -> None:
        with pytest.raises(ValueError, match="SMTP URL"):
            SmtpConfig.from_url(url)

    def test_repr_hides_password(self) -> None:
        cfg = SmtpConfig.from_url("smtps://user:hunter2@smtp.example.com")

        assert "hunter2" not in repr(cfg)


def test_mail_from_must_be_a_single_address() -> None:
    with pytest.raises(ValueError, match="mail_from"):
        SmtpEmailSender(SmtpConfig(host="h", port=25, tls="none"), mail_from="not an address")


async def test_starttls_required_but_unsupported_never_sends_plaintext(
    server: tuple[RecordingHandler, int],
) -> None:
    handler, port = server
    sender = SmtpEmailSender(
        SmtpConfig(host="127.0.0.1", port=port, tls="starttls"),
        mail_from="no-reply@snc.test",
        sleep=Sleeps(),
    )

    with pytest.raises(EmailDeliveryError) as exc:
        await sender.send(OTP)

    assert exc.value.permanent is True
    assert handler.received == []


# ---------------------------------------------------------------- wire format
async def test_wire_format(server: tuple[RecordingHandler, int]) -> None:
    handler, port = server

    message_id = await _sender(port).send(OTP)

    [got] = handler.received
    msg = got.message
    assert got.mail_from == "no-reply@snc.test"  # envelope sender is the bare address
    assert got.rcpt_tos == ("an@example.com",)
    assert msg["From"] == "SNC <no-reply@snc.test>"
    assert msg["Message-ID"] == message_id
    assert message_id.endswith("@snc.test>")
    assert msg["Date"] is not None
    assert msg["Auto-Submitted"] == "auto-generated"  # RFC 3834: suppress auto-replies
    assert msg.get_content_type() == "multipart/alternative"
    assert "Bcc" not in msg


# ---------------------------------------------------------------- retries
async def test_transient_data_reply_is_retried(server: tuple[RecordingHandler, int]) -> None:
    handler, port = server
    handler.data_replies.append("451 4.3.0 Try again later")
    sleeps = Sleeps()

    await _sender(port, sleeps, attempts=2).send(OTP)

    assert len(handler.received) == 1
    assert len(sleeps.calls) == 1


async def test_transient_failure_exhausting_attempts_is_transient_error(
    server: tuple[RecordingHandler, int],
) -> None:
    handler, port = server
    handler.data_replies.extend(["451 busy", "451 busy", "451 busy"])
    sleeps = Sleeps()

    with pytest.raises(EmailDeliveryError) as exc:
        await _sender(port, sleeps, attempts=3).send(OTP)

    assert exc.value.permanent is False
    assert handler.received == []
    assert len(sleeps.calls) == 2  # between attempts, not after the last
    assert sleeps.calls == sorted(sleeps.calls)  # non-decreasing backoff


async def test_permanent_data_reply_is_not_retried(server: tuple[RecordingHandler, int]) -> None:
    handler, port = server
    handler.data_replies.append("554 5.7.1 Message rejected as spam")
    sleeps = Sleeps()

    with pytest.raises(EmailDeliveryError) as exc:
        await _sender(port, sleeps, attempts=3).send(OTP)

    assert exc.value.permanent is True
    assert sleeps.calls == []


async def test_connection_refused_is_transient_and_retried() -> None:
    sleeps = Sleeps()

    with pytest.raises(EmailDeliveryError) as exc:
        await _sender(free_port(), sleeps, attempts=2).send(OTP)

    assert exc.value.permanent is False
    assert len(sleeps.calls) == 1


# ---------------------------------------------------------------- time bound
@pytest.fixture
async def silent_server() -> AsyncIterator[int]:
    """Accepts TCP connections and never says a word (no SMTP greeting)."""

    async def hang(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.read()  # until client gives up
        writer.close()

    srv = await asyncio.start_server(hang, "127.0.0.1", 0)
    port: int = srv.sockets[0].getsockname()[1]
    async with srv:
        yield port


async def test_unresponsive_server_times_out(silent_server: int) -> None:
    sender = _sender(silent_server, attempts=2, timeout=0.2)

    async with asyncio.timeout(3):  # the test itself must not hang
        with pytest.raises(EmailDeliveryError) as exc:
            await sender.send(OTP)

    assert exc.value.permanent is False


# ---------------------------------------------------------------- log hygiene
async def test_logs_never_contain_code_or_full_address(
    server: tuple[RecordingHandler, int], caplog: pytest.LogCaptureFixture
) -> None:
    handler, port = server
    handler.data_replies.append("451 busy")
    caplog.set_level(logging.DEBUG, logger="snc.mail")

    await _sender(port, attempts=2).send(OTP)
    handler.rejected.add(OTP.to)
    with pytest.raises(EmailDeliveryError):
        await _sender(port).send(OTP)

    assert caplog.records  # it does log
    assert "482915" not in caplog.text
    assert "an@example.com" not in caplog.text
    assert "a***@example.com" in caplog.text
