"""SMTP implementation of ``EmailSender`` (aiosmtplib).

TLS policy — no opportunistic STARTTLS, because a network attacker can strip the STARTTLS
capability and force plaintext (RFC 3207 §6; RFC 8314 recommends implicit TLS):

==========================  ============  ============
URL                         Mode          Default port
==========================  ============  ============
``smtps://host``            implicit TLS  465
``smtp://host``             STARTTLS, required (fails if the server doesn't offer it)  587
``smtp://loopback``         plaintext     25
``smtp://host?tls=off``     plaintext (explicit opt-out, e.g. Mailpit in a compose net)
==========================  ============  ============

Retry policy: only transient failures (4xx replies, connect/timeout/disconnect) are retried,
with exponential backoff; 5xx replies, auth and TLS errors fail fast as permanent.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr
from typing import Final, Literal, Self
from urllib.parse import parse_qs, unquote, urlsplit

import aiosmtplib

from snc.mail.contract import EmailDeliveryError, OutgoingEmail, mask_address

log = logging.getLogger("snc.mail")

TlsMode = Literal["implicit", "starttls", "none"]
Sleep = Callable[[float], Awaitable[None]]

_SMTPS_PORT: Final = 465
_SUBMISSION_PORT: Final = 587
_SMTP_PORT: Final = 25
_PERMANENT_FROM: Final = 500  # SMTP reply code class 5yz (RFC 5321 §4.2.1)


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@dataclass(frozen=True, slots=True)
class SmtpConfig:
    host: str
    port: int
    tls: TlsMode
    username: str | None = None
    password: str | None = field(default=None, repr=False)

    @classmethod
    def from_url(cls, url: str) -> Self:
        """Parse ``smtp[s]://[user[:pass]@]host[:port][?tls=off]`` (user/pass percent-encoded)."""
        parts = urlsplit(url)
        if parts.scheme not in {"smtp", "smtps"}:
            raise ValueError("SMTP URL must start with smtp:// or smtps://")
        host = parts.hostname
        if not host:
            raise ValueError("SMTP URL must include a host")
        try:
            explicit_port = parts.port
        except ValueError as exc:
            raise ValueError("SMTP URL has an invalid port") from exc

        tls_opts = parse_qs(parts.query).get("tls", [])
        if tls_opts not in ([], ["off"]):
            raise ValueError("SMTP URL: the only supported option is tls=off")
        opt_out = tls_opts == ["off"]

        tls: TlsMode
        if parts.scheme == "smtps":
            if opt_out:
                raise ValueError("SMTP URL: smtps:// cannot be combined with tls=off")
            tls, default_port = "implicit", _SMTPS_PORT
        elif opt_out or _is_loopback(host):
            tls, default_port = "none", _SMTP_PORT
        else:
            tls, default_port = "starttls", _SUBMISSION_PORT

        return cls(
            host=host,
            port=explicit_port or default_port,
            tls=tls,
            username=unquote(parts.username) if parts.username else None,
            password=unquote(parts.password) if parts.password else None,
        )


def _classify(exc: Exception) -> EmailDeliveryError:
    """Map a transport exception to the contract's error. Messages carry SMTP codes only —
    never server text, which may echo the recipient address."""
    match exc:
        case aiosmtplib.SMTPRecipientsRefused():
            codes = [r.code for r in exc.recipients]
            permanent = all(c >= _PERMANENT_FROM for c in codes)
            return EmailDeliveryError(f"recipient refused ({codes})", permanent=permanent)
        case aiosmtplib.SMTPAuthenticationError():
            return EmailDeliveryError(f"SMTP authentication failed ({exc.code})", permanent=True)
        case aiosmtplib.SMTPResponseException():
            permanent = exc.code >= _PERMANENT_FROM
            return EmailDeliveryError(
                f"SMTP {type(exc).__name__} ({exc.code})", permanent=permanent
            )
        case (
            aiosmtplib.SMTPTimeoutError()
            | aiosmtplib.SMTPConnectError()
            | aiosmtplib.SMTPServerDisconnected()
            | OSError()  # includes TimeoutError from the per-attempt deadline
        ):
            return EmailDeliveryError(f"SMTP unreachable ({type(exc).__name__})", permanent=False)
        case _:
            # e.g. STARTTLS required but not offered, SMTPNotSupported: configuration, not luck.
            return EmailDeliveryError(f"SMTP error ({type(exc).__name__})", permanent=True)


class SmtpEmailSender:
    """``EmailSender`` over SMTP. One connection per message (no shared state → concurrency-safe;
    at OTP volumes the extra handshake is irrelevant)."""

    def __init__(
        self,
        config: SmtpConfig,
        mail_from: str,
        *,
        timeout: float = 10.0,
        attempts: int = 2,
        backoff: float = 0.5,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        """``timeout`` bounds each attempt end-to-end (seconds); ``backoff`` is the first retry
        delay, doubled per attempt. Worst case ~ attempts * timeout + sum(backoff delays)."""
        _, address = parseaddr(mail_from)
        local, at, domain = address.rpartition("@")
        if not (local and at and "." in domain):
            raise ValueError("mail_from must be an address like 'SNC <no-reply@example.com>'")
        if attempts < 1 or timeout <= 0 or backoff < 0:
            raise ValueError("attempts >= 1, timeout > 0, backoff >= 0 required")
        self._config = config
        self._from_header = mail_from
        self._envelope_from = address
        self._msgid_domain = domain
        self._timeout = timeout
        self._attempts = attempts
        self._backoff = backoff
        self._sleep = sleep

    def _build(self, email: OutgoingEmail) -> tuple[EmailMessage, str]:
        message_id = make_msgid(domain=self._msgid_domain)
        msg = EmailMessage()
        msg["From"] = self._from_header
        msg["To"] = email.to
        msg["Subject"] = email.subject  # non-ASCII → RFC 2047 encoded-word by the policy
        msg["Date"] = formatdate(usegmt=True)
        msg["Message-ID"] = message_id
        msg["Auto-Submitted"] = "auto-generated"  # RFC 3834 §5: no vacation auto-replies
        # Quoted-printable is 7-bit safe, so delivery doesn't depend on the relay's 8BITMIME.
        msg.set_content(email.text, cte="quoted-printable")
        if email.html is not None:
            msg.add_alternative(email.html, subtype="html", cte="quoted-printable")
        return msg, message_id

    async def _attempt(self, msg: EmailMessage, recipient: str) -> None:
        cfg = self._config
        async with asyncio.timeout(self._timeout):
            await aiosmtplib.send(
                msg,
                sender=self._envelope_from,
                recipients=[recipient],
                hostname=cfg.host,
                port=cfg.port,
                username=cfg.username,
                password=cfg.password,
                use_tls=cfg.tls == "implicit",
                start_tls=cfg.tls == "starttls",
                timeout=self._timeout,
            )

    async def send(self, email: OutgoingEmail) -> str:
        msg, message_id = self._build(email)
        who = mask_address(email.to)
        for attempt in range(1, self._attempts + 1):
            try:
                await self._attempt(msg, email.to)
            except (aiosmtplib.SMTPException, OSError) as exc:
                error = _classify(exc)
                if error.permanent or attempt == self._attempts:
                    log.warning(
                        "email %s to %s failed (attempt %d/%d, permanent=%s): %s",
                        message_id, who, attempt, self._attempts, error.permanent, error,
                    )  # fmt: skip
                    raise error from exc
                delay = self._backoff * 2 ** (attempt - 1)
                log.info(
                    "email %s to %s attempt %d failed (%s); retrying in %.2fs",
                    message_id, who, attempt, error, delay,
                )  # fmt: skip
                await self._sleep(delay)
            else:
                log.info("email %s accepted for %s (attempt %d)", message_id, who, attempt)
                return message_id
        raise AssertionError("unreachable: loop always returns or raises")
