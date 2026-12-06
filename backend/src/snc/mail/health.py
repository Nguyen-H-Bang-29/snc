"""Relay health for SPEC §4 *Delivery*: ``otp/request`` answers 503 ``email_unavailable`` while the
relay is *known down*, i.e. the last 3 sends all failed transiently within 5 minutes.

A small circuit breaker (Nygard, *Release It!*, 2nd ed., ch. 5): open after N consecutive transient
failures, and it closes again by itself. Once the oldest of those failures is older than the window
the breaker stops reporting "down" (half-open), the next request sends a real probe, and that
send's outcome decides. ``Retry-After`` is the time until that happens.

The state depends only on relay outcomes, never on the address, so the 503 reveals nothing about
accounts. It is per process; with one API process (SPEC §7) that is the whole picture.
"""

from __future__ import annotations

import math
from collections import deque
from datetime import datetime, timedelta
from typing import Final

FAILURES_TO_OPEN: Final = 3
WINDOW: Final = timedelta(minutes=5)


class RelayHealth:
    """Not locked: every caller runs on the one event loop and no method awaits."""

    def __init__(
        self, failures_to_open: int = FAILURES_TO_OPEN, window: timedelta = WINDOW
    ) -> None:
        if failures_to_open < 1 or window <= timedelta(0):
            raise ValueError("failures_to_open >= 1 and a positive window required")
        self._window = window
        self._failures: deque[datetime] = deque(maxlen=failures_to_open)

    def record_success(self) -> None:
        """The relay answered (accepted, or rejected permanently, which is not an outage)."""
        self._failures.clear()

    def record_transient_failure(self, at: datetime) -> None:
        self._failures.append(at)

    def retry_after(self, now: datetime) -> int | None:
        """Seconds until a probe is allowed while the relay is known down; ``None`` if it is not."""
        if len(self._failures) < (self._failures.maxlen or 0):
            return None
        reopen_at = self._failures[0] + self._window
        if reopen_at <= now:
            return None
        return max(1, math.ceil((reopen_at - now).total_seconds()))
