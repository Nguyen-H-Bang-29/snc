"""Pure parts of events: first-fit promotion (B4), local-day boundary, cursors, iCalendar."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import cast
from uuid import UUID, uuid4

import pytest
from hypothesis import given
from hypothesis import strategies as st

from snc import ics
from snc.errors import ApiError
from snc.events import Waiting, decode_cursor, encode_cursor, first_fit, start_of_local_today
from snc.models import Event

queues = st.lists(st.integers(min_value=1, max_value=21), max_size=15).map(
    lambda units: [Waiting(user_id=uuid4(), units=u) for u in units]
)


# ---------------------------------------------------------------- first_fit (properties)
@given(capacity=st.integers(1, 60), going=st.integers(0, 60), queue=queues)
def test_promoted_units_fit_the_free_room(capacity: int, going: int, queue: list[Waiting]) -> None:
    units = {w.user_id: w.units for w in queue}
    promoted = first_fit(capacity, going, queue)
    assert sum(units[u] for u in promoted) <= max(0, capacity - going)


@given(capacity=st.integers(1, 60), going=st.integers(0, 60), queue=queues)
def test_queue_order_is_kept(capacity: int, going: int, queue: list[Waiting]) -> None:
    order = [w.user_id for w in queue]
    promoted = first_fit(capacity, going, queue)
    assert promoted == [u for u in order if u in set(promoted)]


@given(capacity=st.integers(1, 60), going=st.integers(0, 60), queue=queues)
def test_no_remaining_entry_would_fit(capacity: int, going: int, queue: list[Waiting]) -> None:
    promoted = set(first_fit(capacity, going, queue))
    left_room = capacity - going - sum(w.units for w in queue if w.user_id in promoted)
    assert all(w.units > left_room for w in queue if w.user_id not in promoted)


@given(going=st.integers(0, 60), queue=queues)
def test_unlimited_capacity_promotes_everyone(going: int, queue: list[Waiting]) -> None:
    assert first_fit(None, going, queue) == [w.user_id for w in queue]


def test_large_group_does_not_block_smaller_ones() -> None:
    big, small = Waiting(uuid4(), 5), Waiting(uuid4(), 1)
    assert first_fit(10, 8, [big, small]) == [small.user_id]


# ---------------------------------------------------------------- local day
@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 12, 6, 16, 59, tzinfo=UTC), datetime(2026, 12, 5, 17, tzinfo=UTC)),
        (datetime(2026, 12, 6, 17, 0, tzinfo=UTC), datetime(2026, 12, 6, 17, tzinfo=UTC)),
    ],
    ids=["23:59 local", "00:00 local"],
)
def test_start_of_local_today_is_hcm_midnight(now: datetime, expected: datetime) -> None:
    assert start_of_local_today(now) == expected


# ---------------------------------------------------------------- cursors
def test_cursor_round_trips() -> None:
    when, ident = datetime(2026, 12, 6, 12, tzinfo=UTC), uuid4()
    assert decode_cursor(encode_cursor(when, ident)) == (when, ident)


@pytest.mark.parametrize("bad", ["", "!!!", "bm90IGpzb24", "WyJ4Il0", "WyIyMDI2LTEyLTA2IiwgIngiXQ"])
def test_bad_cursor_is_422(bad: str) -> None:
    with pytest.raises(ApiError) as exc:
        decode_cursor(bad)
    assert (exc.value.status, exc.value.code) == (422, "validation_failed")


# ---------------------------------------------------------------- iCalendar (RFC 5545)
def _event(**kw: object) -> Event:
    base: dict[str, object] = {
        "id": UUID("00000000-0000-0000-0000-000000000001"),
        "title": "Cầu lông, tối thứ 3; sân A",
        "location": "Sân\\Hoa Lư",
        "notes": "",
        "starts_at": datetime(2026, 12, 8, 12, 30, tzinfo=UTC),
        "ends_at": None,
        "cancelled_at": None,
    }
    return cast("Event", SimpleNamespace(**(base | kw)))


def _render(**kw: object) -> str:
    return ics.render(
        _event(**kw),
        uid_domain="snc.sarl",
        url="https://snc.sarl/events/1",
        now=datetime(2026, 12, 6, tzinfo=UTC),
    )


def test_ics_has_required_properties_and_crlf() -> None:
    body = _render()
    assert body.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n")
    assert body.endswith("END:VCALENDAR\r\n")
    assert "\nDTSTART:20261208T123000Z\r\n" in body
    assert "UID:00000000-0000-0000-0000-000000000001@snc.sarl" in body
    assert "DTSTAMP:20261206T000000Z" in body
    assert "DTEND" not in body
    assert "STATUS:CONFIRMED" in body
    assert "\n" not in body.replace("\r\n", "")  # no bare LF


def test_ics_has_dtend_right_after_dtstart_when_the_event_ends() -> None:
    body = _render(ends_at=datetime(2026, 12, 8, 14, 30, tzinfo=UTC))
    assert "\r\nDTSTART:20261208T123000Z\r\nDTEND:20261208T143000Z\r\n" in body


def test_ics_escapes_text() -> None:
    body = _render(notes="dòng 1\ndòng 2")
    assert "SUMMARY:Cầu lông\\, tối thứ 3\\; sân A" in body
    assert "LOCATION:Sân\\\\Hoa Lư" in body
    assert "DESCRIPTION:dòng 1\\ndòng 2" in body


def test_ics_marks_cancelled() -> None:
    assert "STATUS:CANCELLED" in _render(cancelled_at=datetime(2026, 12, 7, tzinfo=UTC))


def test_ics_folds_long_lines_on_utf8_boundaries() -> None:
    body = _render(title="Cầu lông " * 30)
    for line in body.split("\r\n"):
        assert len(line.encode()) <= 75
    unfolded = body.replace("\r\n ", "")
    assert "SUMMARY:" + "Cầu lông " * 30 in unfolded
