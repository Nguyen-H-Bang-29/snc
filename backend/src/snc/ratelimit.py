"""In-process sliding-window limits (SPEC v0.11 §4 *Per-IP limit*, *Password* throttle).

``SlidingWindow`` keeps, per key, the timestamps of the last ``limit`` events inside ``window``
(a sliding log; exact, O(limit) memory per key). A key is over the limit when it already holds
``limit`` events newer than ``now - window``; ``Retry-After`` is the time until the oldest of them
leaves the window.

State is per process and lost on restart: SPEC §1/§7 run one API process, and a restart only
gives an attacker a fresh 15-minute budget, which the per-email limits (stored in Postgres) still
cap. Memory is bounded by sweeping idle keys once the map grows past ``max_keys``.
"""

from __future__ import annotations

import math
from collections import deque
from datetime import datetime, timedelta
from typing import Final

_DEFAULT_MAX_KEYS: Final = 10_000


class SlidingWindow:
    """Not locked: callers run on one event loop and no method awaits."""

    def __init__(self, limit: int, window: timedelta, *, max_keys: int = _DEFAULT_MAX_KEYS) -> None:
        if limit < 1 or window <= timedelta(0) or max_keys < 1:
            raise ValueError("limit >= 1, a positive window and max_keys >= 1 required")
        self._limit = limit
        self._window = window
        self._max_keys = max_keys
        self._events: dict[str, deque[datetime]] = {}

    @property
    def limit(self) -> int:
        return self._limit

    @property
    def window(self) -> timedelta:
        return self._window

    def _live(self, key: str, now: datetime) -> deque[datetime] | None:
        events = self._events.get(key)
        if events is None:
            return None
        while events and events[0] <= now - self._window:
            events.popleft()
        if not events:
            del self._events[key]
            return None
        return events

    def retry_after(self, key: str, now: datetime) -> int | None:
        """Seconds until ``key`` may act again, or ``None`` if it is under the limit."""
        events = self._live(key, now)
        if events is None or len(events) < self._limit:
            return None
        return max(1, math.ceil((events[0] + self._window - now).total_seconds()))

    def record(self, key: str, now: datetime) -> None:
        events = self._live(key, now)
        if events is None:
            if len(self._events) >= self._max_keys:
                self._sweep(now)
            events = self._events[key] = deque(maxlen=self._limit)
        events.append(now)

    def reset(self, key: str) -> None:
        self._events.pop(key, None)

    def _sweep(self, now: datetime) -> None:
        for key in list(self._events):
            self._live(key, now)
