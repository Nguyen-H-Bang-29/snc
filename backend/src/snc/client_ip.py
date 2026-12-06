"""Client IP for rate limiting (SPEC v0.11 §4 *Per-IP limit*).

Behind Fly's proxy the TCP peer is the proxy, so the real client comes from ``Fly-Client-IP``,
which Fly sets itself and overwrites if a client sends one
(https://fly.io/docs/networking/request-headers/). It is trusted only when
``SNC_CLIENT_IP_HEADER=fly-client-ip`` says we are deployed there. ``X-Forwarded-For`` is never
read: any client can prepend entries to it.
"""

from __future__ import annotations

import ipaddress
from datetime import UTC, datetime
from typing import Final

from fastapi import Request

from snc.errors import ApiError
from snc.ratelimit import SlidingWindow
from snc.routers._common import AppSettings

FLY_HEADER: Final = "fly-client-ip"
_UNKNOWN: Final = "unknown"


def client_ip(request: Request, header: str) -> str:
    """Canonical text form, so ``::ffff:1.2.3.4`` and ``1.2.3.4`` share one budget."""
    raw = request.headers.get(header) if header else None
    if raw is None:
        raw = request.client.host if request.client else _UNKNOWN
    try:
        ip = ipaddress.ip_address(raw.strip())
    except ValueError:
        return _UNKNOWN  # malformed: one shared bucket, so garbage cannot mint fresh budgets
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return str(ip)


async def ip_budget(request: Request, settings: AppSettings) -> None:
    """Route dependency: one shared budget for the sign-in endpoints → 429 with Retry-After."""
    limiter: SlidingWindow = request.app.state.ip_limiter
    key = client_ip(request, settings.client_ip_header)
    now = datetime.now(UTC)
    retry = limiter.retry_after(key, now)
    if retry is not None:
        raise ApiError(429, "rate_limited", headers={"Retry-After": str(retry)})
    limiter.record(key, now)
