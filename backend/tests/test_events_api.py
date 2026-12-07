"""Events over HTTP (SPEC §3 B1-B5, B7-B9; §4 RSVP).

Members: host H, and A, B, C, D (all children of root R).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from snc.events import start_of_local_today
from snc.models import Event, User
from snc.settings import SESSION_COOKIE
from tests.factories import make_session, make_user

pytestmark = pytest.mark.db

JSON_CT = {"content-type": "application/json"}  # SPEC §6: DELETE is a mutation too
SOON = datetime.now(UTC).replace(microsecond=0) + timedelta(days=2)
WEEK_TD = timedelta(days=7)


@dataclass(frozen=True, slots=True)
class People:
    root: User
    host: User
    a: User
    b: User
    c: User
    d: User


@pytest.fixture
async def people(db: AsyncSession) -> People:
    root = await make_user(db, "u1")
    return People(
        root=root,
        host=await make_user(db, "u2", root),
        a=await make_user(db, "u3", root),
        b=await make_user(db, "u4", root),
        c=await make_user(db, "u5", root),
        d=await make_user(db, "u6", root),
    )


class Api:
    """One client, switching identity per call."""

    def __init__(self, api: AsyncClient, db: AsyncSession) -> None:
        self._api, self._db = api, db

    async def as_(self, user: User) -> AsyncClient:
        self._api.cookies.set(SESSION_COOKIE, await make_session(self._db, user), domain="snc.test")
        return self._api

    async def create(self, user: User, **fields: Any) -> dict[str, Any]:
        body = {"title": "Cầu lông", "starts_at": SOON.isoformat(), "location": "Sân A"} | fields
        resp = await (await self.as_(user)).post("/api/events", json=body)
        assert resp.status_code == 201, resp.text
        out: dict[str, Any] = resp.json()
        return out

    async def join(self, user: User, event_id: str, guests: int = 0) -> Response:
        return await (await self.as_(user)).put(
            f"/api/events/{event_id}/rsvp", json={"guests": guests}
        )

    async def leave(self, user: User, event_id: str) -> Response:
        return await (await self.as_(user)).delete(f"/api/events/{event_id}/rsvp", headers=JSON_CT)


@pytest.fixture
def c(api: AsyncClient, db: AsyncSession) -> Api:
    return Api(api, db)


def _statuses(event: dict[str, Any]) -> list[tuple[str, str]]:
    return [(r["user"]["display_name"], r["status"]) for r in event["roster"]]


# ---------------------------------------------------------------- create / get / list
async def test_create_defaults_and_location(c: Api, people: People) -> None:
    resp = await (await c.as_(people.host)).post(
        "/api/events",
        json={"title": "Tối thứ 3", "starts_at": SOON.isoformat(), "location": "Sân A"},
    )
    assert resp.status_code == 201
    ev = resp.json()
    assert resp.headers["location"] == f"/api/events/{ev['id']}"
    assert ev["activity"] == "Cầu lông"
    assert (ev["capacity"], ev["notes"], ev["roster"], ev["my_rsvp"]) == (None, "", [], None)
    assert ev["host"]["id"] == str(people.host.id)


async def test_repeat_weeks_creates_independent_copies(
    c: Api, db: AsyncSession, people: People
) -> None:
    first = await c.create(people.host, repeat_weeks=4)
    starts = (
        await db.scalars(
            select(Event.starts_at).where(Event.host_id == people.host.id).order_by(Event.starts_at)
        )
    ).all()
    assert len(starts) == 5
    assert [s - starts[0] for s in starts] == [timedelta(days=7 * i) for i in range(5)]
    assert datetime.fromisoformat(first["starts_at"]) == starts[0]


async def test_create_validation(c: Api, people: People) -> None:
    client = await c.as_(people.host)
    naive = {"title": "x", "starts_at": "2026-12-08T19:00:00", "location": "y"}
    bad_repeat = {"title": "x", "starts_at": SOON.isoformat(), "location": "y", "repeat_weeks": 3}
    assert (await client.post("/api/events", json=naive)).status_code == 422
    assert (await client.post("/api/events", json=bad_repeat)).status_code == 422


async def test_get_unknown_event_is_404(c: Api, people: People) -> None:
    resp = await (await c.as_(people.a)).get("/api/events/00000000-0000-0000-0000-000000000000")
    assert resp.status_code == 404


async def test_list_upcoming_ascending_past_descending_with_paging(
    c: Api, db: AsyncSession, people: People
) -> None:
    now = datetime.now(UTC)
    for days in (3, 1, 2, -1, -3, -2):
        await c.create(
            people.host, title=f"d{days}", starts_at=(now + timedelta(days=days)).isoformat()
        )
    client = await c.as_(people.a)

    p1 = (await client.get("/api/events", params={"limit": 2})).json()
    p2 = (await client.get("/api/events", params={"limit": 2, "cursor": p1["next_cursor"]})).json()
    past = (await client.get("/api/events", params={"scope": "past"})).json()

    assert [e["title"] for e in p1["items"]] == ["d1", "d2"]
    assert [e["title"] for e in p2["items"]] == ["d3"]
    assert p2["next_cursor"] is None
    assert [e["title"] for e in past["items"]] == ["d-1", "d-2", "d-3"]


async def test_todays_earlier_event_stays_upcoming(
    c: Api, db: AsyncSession, people: People
) -> None:
    ev = await c.create(people.host)
    midnight = start_of_local_today(datetime.now(UTC))
    await db.execute(update(Event).values(starts_at=midnight + timedelta(minutes=1)))
    items = (await (await c.as_(people.a)).get("/api/events")).json()["items"]
    assert [e["id"] for e in items] == [ev["id"]]


async def test_list_summary_counts_and_my_rsvp(c: Api, people: People) -> None:
    ev = await c.create(people.host, capacity=2)
    await c.join(people.a, ev["id"], guests=1)
    await c.join(people.b, ev["id"])

    items = (await (await c.as_(people.b)).get("/api/events")).json()["items"]

    (summary,) = items
    assert (summary["going_units"], summary["waitlist_count"]) == (2, 1)
    assert summary["my_rsvp"]["status"] == "waitlist"


async def test_bad_cursor_is_422(c: Api, people: People) -> None:
    resp = await (await c.as_(people.a)).get("/api/events", params={"cursor": "garbage!"})
    assert resp.status_code == 422


# ---------------------------------------------------------------- RSVP
async def test_join_going_then_waitlist(c: Api, people: People) -> None:
    ev = await c.create(people.host, capacity=3)

    first = (await c.join(people.a, ev["id"], guests=1)).json()
    second = (await c.join(people.b, ev["id"], guests=1)).json()

    assert first["my_rsvp"]["status"] == "going"
    assert first["my_rsvp"]["units"] == 2
    assert second["my_rsvp"]["status"] == "waitlist"
    assert (second["going_units"], second["waitlist_count"]) == (2, 1)


async def test_leave_promotes_first_fit_in_join_order(c: Api, people: People) -> None:
    ev = await c.create(people.host, capacity=4)
    await c.join(people.a, ev["id"], guests=3)  # going: 4/4
    await c.join(people.b, ev["id"], guests=2)  # waitlist, 3 units
    await c.join(people.c, ev["id"])  # waitlist, 1 unit
    await c.join(people.d, ev["id"])  # waitlist, 1 unit

    after = (await c.leave(people.a, ev["id"])).json()

    # 4 free: B (3) fits, C (1) fits, D no longer does.
    assert _statuses(after) == [("U4", "going"), ("U5", "going"), ("U6", "waitlist")]


async def test_big_group_does_not_block_smaller(c: Api, people: People) -> None:
    ev = await c.create(people.host, capacity=3)
    await c.join(people.a, ev["id"], guests=2)  # going 3/3
    await c.join(people.b, ev["id"], guests=4)  # waitlist, 5 units: never fits
    await c.join(people.c, ev["id"], guests=1)  # waitlist, 2 units

    after = (await c.leave(people.a, ev["id"])).json()

    assert _statuses(after) == [("U5", "going"), ("U4", "waitlist")]


async def test_left_rows_hidden_and_rejoin_goes_to_the_back(c: Api, people: People) -> None:
    ev = await c.create(people.host, capacity=1)
    await c.join(people.a, ev["id"])
    await c.join(people.b, ev["id"])  # waitlist
    await c.join(people.c, ev["id"])  # waitlist
    await c.leave(people.b, ev["id"])

    after = (await c.join(people.b, ev["id"], guests=0)).json()

    assert _statuses(after) == [("U3", "going"), ("U5", "waitlist"), ("U4", "waitlist")]
    assert after["my_rsvp"]["left_at"] is None


async def test_leave_is_idempotent_and_left_reads_as_no_rsvp(c: Api, people: People) -> None:
    """openapi EventSummary.my_rsvp: "null if none or left" (FINDINGS F1)."""
    ev = await c.create(people.host)
    await c.join(people.a, ev["id"])
    assert (await c.leave(people.a, ev["id"])).status_code == 200
    again = await c.leave(people.a, ev["id"])
    assert again.status_code == 200
    assert again.json()["my_rsvp"] is None
    assert again.json()["roster"] == []
    client = await c.as_(people.a)
    assert (await client.get(f"/api/events/{ev['id']}")).json()["my_rsvp"] is None
    (summary,) = (await client.get("/api/events")).json()["items"]
    assert summary["my_rsvp"] is None
    never = await c.leave(people.b, ev["id"])
    assert (never.status_code, never.json()["my_rsvp"]) == (200, None)


async def test_going_cannot_raise_guests_past_capacity(c: Api, people: People) -> None:
    ev = await c.create(people.host, capacity=3)
    await c.join(people.a, ev["id"], guests=1)
    await c.join(people.b, ev["id"])  # 3/3

    too_many = await c.join(people.a, ev["id"], guests=2)
    fewer = await c.join(people.a, ev["id"], guests=0)

    assert (too_many.status_code, too_many.json()["code"]) == (409, "guests_exceed_capacity")
    assert fewer.status_code == 200
    assert fewer.json()["going_units"] == 2


async def test_fewer_guests_promotes_the_waitlist(c: Api, people: People) -> None:
    ev = await c.create(people.host, capacity=3)
    await c.join(people.a, ev["id"], guests=2)
    await c.join(people.b, ev["id"])  # waitlist

    after = (await c.join(people.a, ev["id"], guests=1)).json()

    assert _statuses(after) == [("U3", "going"), ("U4", "going")]


async def test_waitlisted_guest_change_keeps_queue_position(c: Api, people: People) -> None:
    ev = await c.create(people.host, capacity=1)
    await c.join(people.a, ev["id"])
    await c.join(people.b, ev["id"], guests=2)
    await c.join(people.c, ev["id"])

    after = (await c.join(people.b, ev["id"], guests=1)).json()

    assert _statuses(after) == [("U3", "going"), ("U4", "waitlist"), ("U5", "waitlist")]
    assert after["roster"][1]["guests"] == 1


async def test_cut_member_shows_inactive_in_roster(
    c: Api, db: AsyncSession, people: People
) -> None:
    ev = await c.create(people.host)
    await c.join(people.a, ev["id"])
    await db.execute(update(User).where(User.id == people.a.id).values(revoked_at=func.now()))

    roster = (await (await c.as_(people.b)).get(f"/api/events/{ev['id']}")).json()["roster"]

    assert roster[0]["user"]["active"] is False


# ---------------------------------------------------------------- edit / cancel / repeat
async def test_only_host_edits_and_cancels(c: Api, people: People) -> None:
    ev = await c.create(people.host)
    client = await c.as_(people.a)
    assert (await client.patch(f"/api/events/{ev['id']}", json={"title": "x"})).status_code == 403
    assert (await client.post(f"/api/events/{ev['id']}/cancel", json={})).status_code == 403


async def test_patch_fields_and_null_rules(c: Api, people: People) -> None:
    ev = await c.create(people.host, capacity=5, notes="n")
    client = await c.as_(people.host)

    ok = await client.patch(f"/api/events/{ev['id']}", json={"title": "Mới", "capacity": None})
    bad = await client.patch(f"/api/events/{ev['id']}", json={"title": None})

    assert ok.status_code == 200
    assert (ok.json()["title"], ok.json()["capacity"], ok.json()["notes"]) == ("Mới", None, "n")
    assert ok.json()["updated_at"] >= ev["updated_at"]
    assert bad.status_code == 422


async def test_raising_capacity_promotes_lowering_never_demotes(c: Api, people: People) -> None:
    ev = await c.create(people.host, capacity=1)
    await c.join(people.a, ev["id"])
    await c.join(people.b, ev["id"])
    host = await c.as_(people.host)

    raised = (await host.patch(f"/api/events/{ev['id']}", json={"capacity": 2})).json()
    lowered = (await host.patch(f"/api/events/{ev['id']}", json={"capacity": 1})).json()

    assert _statuses(raised) == [("U3", "going"), ("U4", "going")]
    assert _statuses(lowered) == [("U3", "going"), ("U4", "going")]
    assert (await c.join(people.c, ev["id"])).json()["my_rsvp"]["status"] == "waitlist"


async def test_cancel_is_idempotent_and_freezes_rsvps(c: Api, people: People) -> None:
    ev = await c.create(people.host)
    host = await c.as_(people.host)
    first = await host.post(f"/api/events/{ev['id']}/cancel", json={})
    second = await host.post(f"/api/events/{ev['id']}/cancel", json={})

    assert first.status_code == second.status_code == 200
    assert first.json()["cancelled_at"] == second.json()["cancelled_at"] is not None
    join = await c.join(people.a, ev["id"])
    edit = await (await c.as_(people.host)).patch(f"/api/events/{ev['id']}", json={"title": "x"})
    assert (join.status_code, join.json()["code"]) == (409, "event_cancelled")
    assert (edit.status_code, edit.json()["code"]) == (409, "event_cancelled")
    got = await (await c.as_(people.a)).get(f"/api/events/{ev['id']}")
    assert (got.status_code, got.json()["cancelled_at"]) == (200, first.json()["cancelled_at"])


@pytest.mark.parametrize(("scope", "first_in_days"), [("upcoming", 2), ("past", -30)])
async def test_cancelled_events_leave_the_list_but_still_load_by_id(
    c: Api, people: People, db: AsyncSession, scope: str, first_in_days: int
) -> None:
    """SPEC v0.19 B9: weeks 1 (`this`) and 3-4 (`following`) are cancelled; pages stay full."""
    start = datetime.now(UTC).replace(microsecond=0) + timedelta(days=first_in_days)
    first = await c.create(people.host, starts_at=start.isoformat(), repeat_weeks=4)
    w0, w1, w2, w3, w4 = await _series(db, first["series_id"])
    host = await c.as_(people.host)
    await host.post(f"/api/events/{w1.id}/cancel", json={})
    await host.post(f"/api/events/{w3.id}/cancel?scope=following", json={})
    client = await c.as_(people.a)

    p1 = (await client.get("/api/events", params={"scope": scope, "limit": 1})).json()
    p2 = (
        await client.get(
            "/api/events", params={"scope": scope, "limit": 1, "cursor": p1["next_cursor"]}
        )
    ).json()
    cancelled = [(await client.get(f"/api/events/{e.id}")).json() for e in (w1, w3, w4)]

    kept = [str(w0.id), str(w2.id)]
    listed = [e["id"] for e in p1["items"] + p2["items"]]
    assert listed == (kept if scope == "upcoming" else kept[::-1])
    assert p2["next_cursor"] is None
    assert [e["id"] for e in cancelled] == [str(w1.id), str(w3.id), str(w4.id)]
    assert all(e["cancelled_at"] is not None for e in cancelled)


async def test_repeat_copies_plus_a_week_with_caller_as_host(c: Api, people: People) -> None:
    ev = await c.create(people.host, capacity=8, notes="mang vợt")
    await c.join(people.a, ev["id"])

    resp = await (await c.as_(people.b)).post(f"/api/events/{ev['id']}/repeat", json={})

    assert resp.status_code == 201
    copy = resp.json()
    assert resp.headers["location"] == f"/api/events/{copy['id']}"
    assert copy["host"]["id"] == str(people.b.id)
    shift = datetime.fromisoformat(copy["starts_at"]) - datetime.fromisoformat(ev["starts_at"])
    assert shift == timedelta(days=7)
    assert (copy["capacity"], copy["notes"], copy["roster"]) == (8, "mang vợt", [])


# ---------------------------------------------------------------- ics
async def test_ics_download(c: Api, people: People) -> None:
    ev = await c.create(people.host, title="Cầu lông, tối")

    resp = await (await c.as_(people.a)).get(f"/api/events/{ev['id']}/ics")

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/calendar")
    assert "attachment" in resp.headers["content-disposition"]
    assert "SUMMARY:Cầu lông\\, tối" in resp.text
    assert f"UID:{ev['id']}@" in resp.text


async def test_events_need_a_session(api: AsyncClient) -> None:
    assert (await api.get("/api/events")).status_code == 401


# ---------------------------------------------------------------- series (SPEC v0.14 §4 Series)
async def _series(db: AsyncSession, series_id: str) -> list[Event]:
    rows = await db.execute(
        select(Event).where(Event.series_id == series_id).order_by(Event.starts_at)
    )
    events = list(rows.scalars())
    for e in events:
        await db.refresh(e)
    return events


async def test_repeat_weeks_copies_share_a_series_one_offs_have_none(
    c: Api, people: People, db: AsyncSession
) -> None:
    one_off = await c.create(people.host)
    first = await c.create(people.host, repeat_weeks=4)

    assert one_off["series_id"] is None
    assert first["series_id"] is not None
    assert len(await _series(db, first["series_id"])) == 5


async def test_repeat_joins_or_starts_the_series(c: Api, people: People) -> None:
    one_off = await c.create(people.host)
    copy = (
        await (await c.as_(people.a)).post(f"/api/events/{one_off['id']}/repeat", json={})
    ).json()
    source = (await (await c.as_(people.a)).get(f"/api/events/{one_off['id']}")).json()
    again = (await (await c.as_(people.a)).post(f"/api/events/{copy['id']}/repeat", json={})).json()

    assert copy["series_id"] is not None
    assert source["series_id"] == copy["series_id"] == again["series_id"]


async def test_following_edits_this_and_later_and_shifts_the_time(
    c: Api, people: People, db: AsyncSession
) -> None:
    first = await c.create(people.host, repeat_weeks=4)
    sid = first["series_id"]
    w = await _series(db, sid)
    old = [e.starts_at for e in w]
    await (await c.as_(people.host)).post(f"/api/events/{w[4].id}/cancel", json={})

    resp = await (await c.as_(people.host)).patch(
        f"/api/events/{w[1].id}?scope=following",
        json={"location": "Sân B", "starts_at": (old[1] + timedelta(minutes=30)).isoformat()},
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["location"] == "Sân B"
    after = await _series(db, sid)
    assert [e.location for e in after] == ["Sân A", "Sân B", "Sân B", "Sân B", "Sân A"]
    assert [e.starts_at - o for e, o in zip(after, old, strict=True)] == [
        timedelta(0),
        timedelta(minutes=30),
        timedelta(minutes=30),
        timedelta(minutes=30),
        timedelta(0),
    ]  # w[4] is cancelled: left alone


async def test_this_scope_is_the_default(c: Api, people: People, db: AsyncSession) -> None:
    first = await c.create(people.host, repeat_weeks=4)
    await (await c.as_(people.host)).patch(f"/api/events/{first['id']}", json={"title": "Đổi"})
    assert [e.title for e in await _series(db, first["series_id"])] == ["Đổi"] + ["Cầu lông"] * 4


async def test_following_skips_copies_hosted_by_someone_else(
    c: Api, people: People, db: AsyncSession
) -> None:
    first = await c.create(people.host)
    theirs = (
        await (await c.as_(people.a)).post(f"/api/events/{first['id']}/repeat", json={})
    ).json()

    await (await c.as_(people.host)).patch(
        f"/api/events/{first['id']}?scope=following", json={"title": "Mới"}
    )

    titles = {str(e.id): e.title for e in await _series(db, theirs["series_id"])}
    assert titles == {first["id"]: "Mới", theirs["id"]: "Cầu lông"}


async def test_following_raises_capacity_and_promotes_per_event(
    c: Api, people: People, db: AsyncSession
) -> None:
    first = await c.create(people.host, capacity=1, repeat_weeks=4)
    w0, w1, *_ = await _series(db, first["series_id"])
    for e in (w0, w1):
        await c.join(people.a, str(e.id))
        await c.join(people.b, str(e.id))  # waitlist

    await (await c.as_(people.host)).patch(
        f"/api/events/{w0.id}?scope=following", json={"capacity": 2}
    )

    for e in (w0, w1):
        got = (await (await c.as_(people.b)).get(f"/api/events/{e.id}")).json()
        assert got["my_rsvp"]["status"] == "going"


async def test_cancel_following_leaves_earlier_events(
    c: Api, people: People, db: AsyncSession
) -> None:
    first = await c.create(people.host, repeat_weeks=4)
    _, w1, *_ = await _series(db, first["series_id"])

    resp = await (await c.as_(people.host)).post(
        f"/api/events/{w1.id}/cancel?scope=following", json={}
    )

    assert resp.status_code == 200
    assert [e.cancelled_at is not None for e in await _series(db, first["series_id"])] == [
        False
    ] + [True] * 4


async def test_following_without_a_series_is_this(c: Api, people: People) -> None:
    ev = await c.create(people.host)
    resp = await (await c.as_(people.host)).patch(
        f"/api/events/{ev['id']}?scope=following", json={"title": "Một mình"}
    )
    assert (resp.status_code, resp.json()["title"]) == (200, "Một mình")


async def test_bad_scope_is_422(c: Api, people: People) -> None:
    ev = await c.create(people.host)
    resp = await (await c.as_(people.host)).post(
        f"/api/events/{ev['id']}/cancel?scope=all", json={}
    )
    assert resp.status_code == 422


# ---------------------------------------------------------------- repeat n weeks (SPEC v0.15)
async def _repeat(c: Api, user: User, event_id: object, **body: Any) -> Response:
    return await (await c.as_(user)).post(f"/api/events/{event_id}/repeat", json=body)


async def test_repeat_n_weeks_from_a_one_off(c: Api, people: People, db: AsyncSession) -> None:
    ev = await c.create(people.host)

    resp = await _repeat(c, people.a, ev["id"], weeks=3)

    assert resp.status_code == 201, resp.text
    first = resp.json()
    assert resp.headers["location"] == f"/api/events/{first['id']}"
    series = await _series(db, first["series_id"])
    assert [e.starts_at - SOON for e in series] == [WEEK_TD * k for k in range(4)]
    assert [e.host_id for e in series[1:]] == [people.a.id] * 3


async def test_repeat_from_mid_series_appends_after_the_last(
    c: Api, people: People, db: AsyncSession
) -> None:
    first = await c.create(people.host, repeat_weeks=4)
    w = await _series(db, first["series_id"])

    resp = await _repeat(c, people.host, w[1].id)

    assert resp.json()["starts_at"] == (w[4].starts_at + WEEK_TD).isoformat()
    starts = [e.starts_at for e in await _series(db, first["series_id"])]
    assert len(starts) == len(set(starts)) == 6


async def test_repeat_skips_a_cancelled_tail_and_copies_the_tapped_fields(
    c: Api, people: People, db: AsyncSession
) -> None:
    first = await c.create(people.host, repeat_weeks=4)
    w = await _series(db, first["series_id"])
    host = await c.as_(people.host)
    await host.post(f"/api/events/{w[4].id}/cancel", json={})
    await host.patch(f"/api/events/{w[1].id}", json={"title": "Đôi nam"})

    copy = (await _repeat(c, people.host, w[1].id)).json()

    assert copy["starts_at"] == (w[3].starts_at + WEEK_TD).isoformat()
    assert copy["title"] == "Đôi nam"


async def test_repeat_with_every_occurrence_cancelled_anchors_on_the_tapped_event(
    c: Api, people: People
) -> None:
    ev = await c.create(people.host)
    await (await c.as_(people.host)).post(f"/api/events/{ev['id']}/cancel", json={})

    copy = (await _repeat(c, people.host, ev["id"], weeks=1)).json()

    assert copy["starts_at"] == (SOON + WEEK_TD).isoformat()
    assert copy["cancelled_at"] is None


@pytest.mark.parametrize("weeks", [0, 13, "4"])
async def test_repeat_weeks_out_of_range_is_422(c: Api, people: People, weeks: object) -> None:
    ev = await c.create(people.host)
    assert (await _repeat(c, people.host, ev["id"], weeks=weeks)).status_code == 422


async def test_repeat_without_a_body_is_one_week(c: Api, people: People) -> None:
    ev = await c.create(people.host)
    resp = await (await c.as_(people.host)).post(f"/api/events/{ev['id']}/repeat", headers=JSON_CT)
    assert resp.status_code == 201, resp.text
    assert resp.json()["starts_at"] == (SOON + WEEK_TD).isoformat()
