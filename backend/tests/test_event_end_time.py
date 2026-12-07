"""Optional event end time (SPEC v0.22 §4 End time): bounds, the duration kept on edit, series,
copies, DTEND."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from snc.models import Event, User
from snc.settings import SESSION_COOKIE
from tests.factories import make_session, make_user

pytestmark = pytest.mark.db

START = datetime.now(UTC).replace(microsecond=0) + timedelta(days=2)
H = timedelta(hours=1)
WEEK = timedelta(days=7)


@pytest.fixture
async def host(api: AsyncClient, db: AsyncSession) -> User:
    """The client is signed in as the host (a root)."""
    user = await make_user(db, "u1")
    api.cookies.set(SESSION_COOKIE, await make_session(db, user), domain="snc.test")
    return user


async def _create(api: AsyncClient, **fields: Any) -> Response:
    body = {"title": "Cầu lông", "starts_at": START.isoformat(), "location": "Sân A"} | fields
    return await api.post("/api/events", json=body)


async def _made(api: AsyncClient, hours: float | None = 2, **fields: Any) -> dict[str, Any]:
    if hours is not None:
        fields["ends_at"] = (START + hours * H).isoformat()
    resp = await _create(api, **fields)
    assert resp.status_code == 201, resp.text
    out: dict[str, Any] = resp.json()
    return out


async def _patch(api: AsyncClient, event_id: object, scope: str = "this", **body: Any) -> Response:
    return await api.patch(f"/api/events/{event_id}?scope={scope}", json=body)


def _at(value: str | None) -> datetime | None:
    return None if value is None else datetime.fromisoformat(value)


async def _durations(db: AsyncSession, series_id: str) -> list[timedelta | None]:
    db.expire_all()
    rows = await db.execute(
        select(Event).where(Event.series_id == series_id).order_by(Event.starts_at)
    )
    return [None if e.ends_at is None else e.ends_at - e.starts_at for e in rows.scalars()]


async def _ids(db: AsyncSession, series_id: str) -> list[Any]:
    rows = await db.execute(
        select(Event.id).where(Event.series_id == series_id).order_by(Event.starts_at)
    )
    return list(rows.scalars())


# ---------------------------------------------------------------- create / read
async def test_end_time_is_returned_by_get_and_list_and_null_without_one(
    api: AsyncClient, host: User
) -> None:
    timed = await _made(api, 2)
    open_ended = await _made(api, None, starts_at=(START + H).isoformat())

    got = (await api.get(f"/api/events/{timed['id']}")).json()
    listed = (await api.get("/api/events")).json()["items"]

    assert _at(timed["ends_at"]) == _at(got["ends_at"]) == START + 2 * H
    assert open_ended["ends_at"] is None
    assert [_at(e["ends_at"]) for e in listed] == [START + 2 * H, None]


@pytest.mark.parametrize("hours", [0, -1, 24.5])
async def test_end_must_be_after_start_and_within_24_hours(
    api: AsyncClient, host: User, hours: float
) -> None:
    resp = await _create(api, ends_at=(START + hours * H).isoformat())

    assert (resp.status_code, resp.json()["code"]) == (422, "validation_failed")


async def test_exactly_24_hours_and_explicit_null_are_accepted(
    api: AsyncClient, host: User
) -> None:
    full_day = await _made(api, 24)
    nulled = await _create(api, ends_at=None)

    assert _at(full_day["ends_at"]) == START + 24 * H
    assert (nulled.status_code, nulled.json()["ends_at"]) == (201, None)


async def test_the_database_enforces_the_bounds_too(
    api: AsyncClient, host: User, db: AsyncSession
) -> None:
    ev = await _made(api, 2)

    with pytest.raises(IntegrityError, match="ends_at"):
        async with db.begin_nested():
            await db.execute(
                update(Event).where(Event.id == ev["id"]).values(ends_at=Event.starts_at)
            )


# ---------------------------------------------------------------- edit one event
async def test_moving_the_start_alone_moves_the_end_by_the_same_shift(
    api: AsyncClient, host: User
) -> None:
    ev = await _made(api, 2)

    resp = await _patch(api, ev["id"], starts_at=(START + 3 * H).isoformat())

    assert resp.status_code == 200
    assert (_at(resp.json()["starts_at"]), _at(resp.json()["ends_at"])) == (
        START + 3 * H,
        START + 5 * H,
    )


async def test_moving_the_start_of_an_open_ended_event_keeps_it_open_ended(
    api: AsyncClient, host: User
) -> None:
    ev = await _made(api, None)

    resp = await _patch(api, ev["id"], starts_at=(START + H).isoformat())

    assert (resp.status_code, resp.json()["ends_at"]) == (200, None)


async def test_end_can_be_set_changed_with_the_start_and_cleared(
    api: AsyncClient, host: User
) -> None:
    ev = await _made(api, None)

    added = await _patch(api, ev["id"], ends_at=(START + H).isoformat())
    both = await _patch(
        api, ev["id"], starts_at=(START + 2 * H).isoformat(), ends_at=(START + 5 * H).isoformat()
    )
    cleared = await _patch(api, ev["id"], ends_at=None)

    assert _at(added.json()["ends_at"]) == START + H
    assert (_at(both.json()["starts_at"]), _at(both.json()["ends_at"])) == (
        START + 2 * H,
        START + 5 * H,
    )
    assert (cleared.status_code, cleared.json()["ends_at"]) == (200, None)


async def test_a_patch_is_checked_on_the_resulting_event(api: AsyncClient, host: User) -> None:
    ev = await _made(api, 2)

    end_before_start = await _patch(api, ev["id"], ends_at=(START - H).isoformat())
    too_long = await _patch(api, ev["id"], ends_at=(START + 25 * H).isoformat())
    start_past_new_end = await _patch(
        api, ev["id"], starts_at=(START + 4 * H).isoformat(), ends_at=(START + 3 * H).isoformat()
    )
    unchanged = (await api.get(f"/api/events/{ev['id']}")).json()

    for resp in (end_before_start, too_long, start_past_new_end):
        assert (resp.status_code, resp.json()["code"]) == (422, "validation_failed")
    assert _at(unchanged["ends_at"]) == START + 2 * H


# ---------------------------------------------------------------- series
async def test_weekly_copies_and_repeats_take_the_duration(
    api: AsyncClient, host: User, db: AsyncSession
) -> None:
    first = await _made(api, 1.5, repeat_weeks=4)
    sid = first["series_id"]
    ids = await _ids(db, sid)
    await _patch(api, ids[2], ends_at=(START + 2 * WEEK + 3 * H).isoformat())  # week 2: 3 h

    repeated = await api.post(f"/api/events/{ids[2]}/repeat", json={"weeks": 2})
    open_ended = await _made(api, None, starts_at=(START + H).isoformat())
    open_copy = await api.post(f"/api/events/{open_ended['id']}/repeat", json={})

    assert repeated.status_code == 201
    assert await _durations(db, sid) == [1.5 * H] * 2 + [3 * H] + [1.5 * H] * 2 + [3 * H] * 2
    assert _at(repeated.json()["starts_at"]) == START + 5 * WEEK
    assert open_copy.json()["ends_at"] is None


async def test_following_start_shift_moves_each_end_and_keeps_each_duration(
    api: AsyncClient, host: User, db: AsyncSession
) -> None:
    first = await _made(api, 2, repeat_weeks=4)
    sid = first["series_id"]
    ids = await _ids(db, sid)
    await _patch(api, ids[2], ends_at=(START + 2 * WEEK + H).isoformat())  # week 2: 1 h
    await _patch(api, ids[3], ends_at=None)  # week 3: open-ended

    resp = await _patch(api, ids[1], "following", starts_at=(START + WEEK + H / 2).isoformat())

    assert resp.status_code == 200
    assert _at(resp.json()["ends_at"]) == START + WEEK + 2.5 * H
    assert await _durations(db, sid) == [2 * H, 2 * H, H, None, 2 * H]
    starts = (
        await db.execute(select(Event.starts_at).where(Event.id.in_(ids)).order_by(Event.starts_at))
    ).scalars()
    assert [s - START for s in starts] == [timedelta(0)] + [i * WEEK + H / 2 for i in range(1, 5)]


async def test_following_end_applies_as_this_events_new_duration(
    api: AsyncClient, host: User, db: AsyncSession
) -> None:
    first = await _made(api, 2, repeat_weeks=4)
    sid = first["series_id"]
    ids = await _ids(db, sid)
    await _patch(api, ids[2], ends_at=(START + 2 * WEEK + H).isoformat())  # week 2: 1 h
    await _patch(api, ids[3], ends_at=None)  # week 3: open-ended

    resp = await _patch(
        api,
        ids[1],
        "following",
        starts_at=(START + WEEK + H).isoformat(),
        ends_at=(START + WEEK + 4 * H).isoformat(),
    )

    assert resp.status_code == 200
    assert await _durations(db, sid) == [2 * H] + [3 * H] * 4


async def test_following_null_clears_every_affected_end(
    api: AsyncClient, host: User, db: AsyncSession
) -> None:
    first = await _made(api, 2, repeat_weeks=4)
    sid = first["series_id"]
    ids = await _ids(db, sid)

    resp = await _patch(api, ids[3], "following", ends_at=None)

    assert (resp.status_code, resp.json()["ends_at"]) == (200, None)
    assert await _durations(db, sid) == [2 * H] * 3 + [None] * 2


async def test_ics_download_has_dtend_only_with_an_end(api: AsyncClient, host: User) -> None:
    timed = await _made(api, 2)
    open_ended = await _made(api, None)

    with_end = (await api.get(f"/api/events/{timed['id']}/ics")).text
    without = (await api.get(f"/api/events/{open_ended['id']}/ics")).text

    assert f"DTEND:{(START + 2 * H).strftime('%Y%m%dT%H%M%SZ')}\r\n" in with_end
    assert "DTEND" not in without
