"""Relay circuit breaker (SPEC v0.10 §4 Delivery)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from snc.mail.health import RelayHealth

T0 = datetime(2026, 12, 6, tzinfo=UTC)


def _failing(
    times: int, *, start: datetime = T0, gap: timedelta = timedelta(seconds=10)
) -> RelayHealth:
    health = RelayHealth(failures_to_open=3, window=timedelta(minutes=5))
    for i in range(times):
        health.record_transient_failure(start + i * gap)
    return health


def test_fresh_breaker_is_closed() -> None:
    assert RelayHealth().retry_after(T0) is None


def test_two_failures_do_not_open() -> None:
    assert _failing(2).retry_after(T0 + timedelta(seconds=30)) is None


def test_three_failures_open_until_the_oldest_leaves_the_window() -> None:
    health = _failing(3)  # at T0, T0+10s, T0+20s
    assert health.retry_after(T0 + timedelta(seconds=20)) == 280
    assert health.retry_after(T0 + timedelta(minutes=5)) is None  # half-open: probe allowed


def test_failures_spread_wider_than_the_window_do_not_open() -> None:
    assert _failing(3, gap=timedelta(minutes=3)).retry_after(T0 + timedelta(minutes=6)) is None


def test_success_closes_it() -> None:
    health = _failing(3)
    health.record_success()
    assert health.retry_after(T0 + timedelta(seconds=30)) is None


def test_three_failed_probes_reopen_it() -> None:
    health = _failing(3)
    probe_at = T0 + timedelta(minutes=6)
    health.record_transient_failure(probe_at)  # oldest kept is now T0+10s: outside the window
    health.record_transient_failure(probe_at + timedelta(seconds=1))
    health.record_transient_failure(probe_at + timedelta(seconds=2))
    # Open again, measured from the oldest of the last three failures (probe_at).
    assert health.retry_after(probe_at + timedelta(seconds=2)) == 298


def test_retry_after_is_at_least_one_second() -> None:
    health = _failing(3, gap=timedelta(0))
    assert health.retry_after(T0 + timedelta(minutes=5) - timedelta(milliseconds=1)) == 1


@pytest.mark.parametrize(("n", "window"), [(0, timedelta(minutes=1)), (3, timedelta(0))])
def test_rejects_nonsense_settings(n: int, window: timedelta) -> None:
    with pytest.raises(ValueError, match="required"):
        RelayHealth(failures_to_open=n, window=window)
