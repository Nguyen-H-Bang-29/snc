"""Gatherings and RSVPs (SPEC §3 B1-B9, §4 *Series*, *RSVP*).

Waitlist rule (B4): when room appears (a leave, fewer guests, more capacity) waitlisted entries are
promoted in join order, *skipping entries that don't fit* (first-fit), so one large group never
blocks smaller ones behind it. That is the first-fit heuristic for online bin packing with a
single bin (Johnson et al., "Worst-case performance bounds for simple one-dimensional packing
algorithms", SIAM J. Comput. 3(4), 1974), applied in queue order rather than size order to stay
fair. ``first_fit`` is the pure core; the DB functions lock the event row (SELECT ... FOR UPDATE)
for every RSVP mutation, so capacity checks and promotions on one event are serialised.

Time: stored and returned in UTC. "Today" for listEvents is the calendar day in
Asia/Ho_Chi_Minh (UTC+7, no DST since 1975), so "+7 days" is the same instant shift in UTC and in
local wall-clock time.
"""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Final, Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from snc import isolation
from snc.errors import ApiError
from snc.models import Event, Rsvp, User
from snc.tree import Caller, active_clause

LOCAL_TZ: Final = ZoneInfo("Asia/Ho_Chi_Minh")
WEEK: Final = timedelta(days=7)

Scope = Literal["upcoming", "past"]
EditScope = Literal["this", "following"]  # SPEC §4 Series
RsvpStatus = Literal["going", "waitlist", "left"]


# ---------------------------------------------------------------- pure waitlist rule
@dataclass(frozen=True, slots=True)
class Waiting:
    user_id: UUID
    units: int


def first_fit(capacity: int | None, going_units: int, queue: Sequence[Waiting]) -> list[UUID]:
    """Who to promote from ``queue`` (already in join order). Capacity ``None`` = unlimited.

    Invariants (tests/test_events_waitlist.py checks them with Hypothesis): promoted units fit in
    the free room; relative order is kept; afterwards no remaining entry would fit.
    """
    if capacity is None:
        return [w.user_id for w in queue]
    free = capacity - going_units
    promoted: list[UUID] = []
    for w in queue:
        if w.units <= free:
            promoted.append(w.user_id)
            free -= w.units
    return promoted


# ---------------------------------------------------------------- views
@dataclass(frozen=True, slots=True)
class Person:
    id: UUID
    display_name: str
    active: bool


@dataclass(frozen=True, slots=True)
class RsvpView:
    user: Person
    guests: int
    status: RsvpStatus
    joined_at: datetime
    left_at: datetime | None

    @property
    def units(self) -> int:
        return 1 + self.guests


@dataclass(frozen=True, slots=True)
class EventView:
    event: Event
    host: Person
    going_units: int
    waitlist_count: int
    my_rsvp: RsvpView | None
    roster: list[RsvpView]  # going then waitlist, each in join order; never "left"


async def _person(db: AsyncSession, user_id: UUID) -> Person:
    row = (
        await db.execute(
            select(User.id, User.display_name, active_clause(User)).where(User.id == user_id)
        )
    ).one()
    return Person(id=row[0], display_name=row[1], active=bool(row[2]))


async def _rsvps(db: AsyncSession, event_id: UUID) -> list[RsvpView]:
    rows = await db.execute(
        select(Rsvp, User.display_name, active_clause(User))
        .join(User, User.id == Rsvp.user_id)
        .where(Rsvp.event_id == event_id)
        .order_by(Rsvp.joined_at, Rsvp.user_id)
    )
    return [
        RsvpView(
            user=Person(id=r.user_id, display_name=name, active=bool(active)),
            guests=r.guests,
            status=_status(r.status),
            joined_at=r.joined_at,
            left_at=r.left_at,
        )
        for r, name, active in rows
    ]


def _status(raw: str) -> RsvpStatus:
    match raw:
        case "going" | "waitlist" | "left":
            return raw
        case _:
            pass
    raise ValueError(f"unknown RSVP status {raw!r}")  # the CHECK constraint makes this unreachable


async def view(db: AsyncSession, event: Event, caller: Caller) -> EventView:
    rsvps = await _rsvps(db, event.id)
    going = [r for r in rsvps if r.status == "going"]
    waiting = [r for r in rsvps if r.status == "waitlist"]
    # openapi EventSummary.my_rsvp: null if none or left.
    mine = next((r for r in rsvps if r.user.id == caller.user_id and r.status != "left"), None)
    return EventView(
        event=event,
        host=await _person(db, event.host_id),
        going_units=sum(r.units for r in going),
        waitlist_count=len(waiting),
        my_rsvp=mine,
        roster=going + waiting,
    )


# ---------------------------------------------------------------- loading and guards
def _require_host(event: Event, caller: Caller) -> None:
    if event.host_id != caller.user_id:
        raise ApiError(403, "forbidden")


def _require_open(event: Event) -> None:
    if event.cancelled_at is not None:
        raise ApiError(409, "event_cancelled")


async def _going_units(db: AsyncSession, event_id: UUID, *, excluding: UUID | None = None) -> int:
    stmt = select(func.coalesce(func.sum(1 + Rsvp.guests), 0)).where(
        Rsvp.event_id == event_id, Rsvp.status == "going"
    )
    if excluding is not None:
        stmt = stmt.where(Rsvp.user_id != excluding)
    return int((await db.execute(stmt)).scalar_one())


def _fits(capacity: int | None, going_units: int, units: int) -> bool:
    return capacity is None or going_units + units <= capacity


async def promote(db: AsyncSession, event: Event) -> None:
    """Apply ``first_fit`` (caller holds the event row lock)."""
    queue = (
        (
            await db.execute(
                select(Rsvp)
                .where(Rsvp.event_id == event.id, Rsvp.status == "waitlist")
                .order_by(Rsvp.joined_at, Rsvp.user_id)
            )
        )
        .scalars()
        .all()
    )
    if not queue:
        return
    chosen = set(
        first_fit(
            event.capacity,
            await _going_units(db, event.id),
            [Waiting(user_id=r.user_id, units=1 + r.guests) for r in queue],
        )
    )
    for r in queue:
        if r.user_id in chosen:
            r.status = "going"
    await db.flush()


# ---------------------------------------------------------------- event lifecycle
@dataclass(frozen=True, slots=True)
class EventFields:
    title: str
    activity: str
    starts_at: datetime
    location: str
    capacity: int | None
    notes: str
    ends_at: datetime | None = None


MAX_DURATION: Final = timedelta(hours=24)


def check_end(starts_at: datetime, ends_at: datetime | None) -> None:
    """SPEC v0.22 §4 End time: null, or ``starts_at < ends_at <= starts_at + 24 h``; else 422."""
    if ends_at is not None and not starts_at < ends_at <= starts_at + MAX_DURATION:
        raise ApiError(
            422, "validation_failed", "ends_at must be after starts_at and at most 24 hours later."
        )


async def create(
    db: AsyncSession,
    caller: Caller,
    fields: EventFields,
    *,
    repeat_weeks: int,
    series_id: UUID | None = None,
) -> Event:
    """B1: the event plus ``repeat_weeks`` weekly copies, in one transaction. Copies share a new
    series id (SPEC §4 Series) unless ``series_id`` is given. Copies keep the duration."""
    check_end(fields.starts_at, fields.ends_at)
    if series_id is None and repeat_weeks > 0:
        series_id = uuid4()
    now = datetime.now(UTC)
    copies = [
        Event(
            host_id=caller.user_id,
            title=fields.title,
            activity=fields.activity,
            starts_at=fields.starts_at + i * WEEK,
            ends_at=None if fields.ends_at is None else fields.ends_at + i * WEEK,
            location=fields.location,
            capacity=fields.capacity,
            notes=fields.notes,
            series_id=series_id,
            created_at=now,
            updated_at=now,
        )
        for i in range(1 + repeat_weeks)
    ]
    db.add_all(copies)
    await db.flush()
    return copies[0]


def _instant(value: object, name: str) -> datetime | None:
    """A patch value that EventPatch already validated as a Timestamp or null."""
    if value is not None and not isinstance(value, datetime):
        raise TypeError(f"{name} must be a datetime")
    return value


async def _following(db: AsyncSession, caller: Caller, event: Event) -> list[Event]:
    """SPEC §4 Series ``following`` beyond ``event`` itself: later, open events of its series
    hosted by the caller, locked in start order."""
    if event.series_id is None:
        return []
    rows = await db.execute(
        select(Event)
        .where(
            Event.series_id == event.series_id,
            Event.starts_at > event.starts_at,
            Event.host_id == caller.user_id,
            Event.cancelled_at.is_(None),
        )
        .order_by(Event.starts_at, Event.id)
        .with_for_update()
    )
    return list(rows.scalars())


async def update(
    db: AsyncSession,
    caller: Caller,
    event_id: UUID,
    changes: dict[str, object],
    *,
    scope: EditScope = "this",
) -> Event:
    """B9 edit. Raising or clearing capacity promotes; lowering it never demotes anyone.
    ``following`` applies ``starts_at`` to later events as the shift from this event's old start.

    End time (SPEC v0.22 §4): what is kept is the duration. A start moved without ``ends_at``
    carries each event's own end along; ``ends_at`` given applies to every affected event as this
    event's new duration (null clears it). Checked on this event as it would be afterwards."""
    event = await isolation.event(db, caller, event_id, lock=True)
    _require_host(event, caller)
    _require_open(event)
    later = await _following(db, caller, event) if scope == "following" else []
    new_start = _instant(changes.get("starts_at"), "starts_at") or event.starts_at
    shift = new_start - event.starts_at
    sets_end = "ends_at" in changes
    new_end = _instant(changes.get("ends_at"), "ends_at")
    if not sets_end and event.ends_at is not None:
        new_end = event.ends_at + shift
    check_end(new_start, new_end)
    duration = None if new_end is None else new_end - new_start
    others = {k: v for k, v in changes.items() if k not in ("starts_at", "ends_at")}
    now = datetime.now(UTC)
    for target in [event, *later]:
        for name, value in others.items():
            setattr(target, name, value)
        own = None if target.ends_at is None else target.ends_at - target.starts_at
        kept = duration if sets_end else own
        target.starts_at += shift
        target.ends_at = None if kept is None else target.starts_at + kept
        target.updated_at = now
    await db.flush()
    for target in [event, *later]:
        await promote(db, target)
    return event


async def cancel(
    db: AsyncSession, caller: Caller, event_id: UUID, *, scope: EditScope = "this"
) -> Event:
    """B9 cancel: host only, idempotent; the events stay listed, marked."""
    event = await isolation.event(db, caller, event_id, lock=True)
    _require_host(event, caller)
    later = await _following(db, caller, event) if scope == "following" else []
    now = datetime.now(UTC)
    for target in [event, *later]:
        if target.cancelled_at is None:
            target.cancelled_at = now
            target.updated_at = now
    await db.flush()
    return event


async def repeat(db: AsyncSession, caller: Caller, event_id: UUID, *, weeks: int = 1) -> Event:
    """B2 / SPEC §4 Series: append ``weeks`` weekly copies after the series' latest open occurrence
    (the anchor), with this event's fields, empty rosters and the caller as host.

    Works on cancelled events too (repeating last week's cancelled game is a normal thing). A
    transaction-scoped advisory lock per series serialises repeats, so two concurrent ones never
    read the same anchor and stack copies on one date.
    """
    src = await isolation.event(db, caller, event_id, lock=True)
    if src.series_id is None:
        src.series_id = uuid4()
        await db.flush()
    series_id = src.series_id
    await db.execute(
        select(func.pg_advisory_xact_lock(func.hashtextextended(f"series:{series_id}", 0)))
    )
    last_open = (
        await db.execute(
            select(func.max(Event.starts_at)).where(
                Event.series_id == series_id, Event.cancelled_at.is_(None)
            )
        )
    ).scalar()
    anchor = last_open if last_open is not None else src.starts_at
    return await create(
        db,
        caller,
        EventFields(
            title=src.title,
            activity=src.activity,
            starts_at=anchor + WEEK,
            ends_at=None if src.ends_at is None else anchor + WEEK + (src.ends_at - src.starts_at),
            location=src.location,
            capacity=src.capacity,
            notes=src.notes,
        ),
        repeat_weeks=weeks - 1,
        series_id=series_id,
    )


# ---------------------------------------------------------------- RSVP
async def join(db: AsyncSession, caller: Caller, event_id: UUID, guests: int) -> Event:
    """joinEvent (B3, B4, B5): fresh join, or change guests on an active RSVP.

    Fresh join (no row, or ``left``): going if 1 + guests fits, else waitlist at the back.
    Going: may change guests; growing past capacity → 409 guests_exceed_capacity.
    Waitlist: guests change in place, queue position kept. Then the queue is re-run, since
    fewer guests can free room or make this entry fit.
    """
    event = await isolation.event(db, caller, event_id, lock=True)
    _require_open(event)
    now = datetime.now(UTC)
    units = 1 + guests
    rsvp = await db.get(Rsvp, (event.id, caller.user_id))
    others = await _going_units(db, event.id, excluding=caller.user_id)

    if rsvp is None or rsvp.status == "left":
        status = "going" if _fits(event.capacity, others, units) else "waitlist"
        if rsvp is None:
            rsvp = Rsvp(event_id=event.id, user_id=caller.user_id)
            db.add(rsvp)
        rsvp.guests, rsvp.status, rsvp.joined_at, rsvp.left_at = guests, status, now, None
    elif rsvp.status == "going":
        if guests > rsvp.guests and not _fits(event.capacity, others, units):
            raise ApiError(409, "guests_exceed_capacity")
        rsvp.guests = guests
    else:  # waitlist
        rsvp.guests = guests
    await db.flush()
    await promote(db, event)
    return event


async def leave(db: AsyncSession, caller: Caller, event_id: UUID) -> Event:
    """leaveEvent: idempotent; frees room, so the queue is re-run (B4)."""
    event = await isolation.event(db, caller, event_id, lock=True)
    _require_open(event)
    rsvp = await db.get(Rsvp, (event.id, caller.user_id))
    if rsvp is not None and rsvp.status != "left":
        rsvp.status = "left"
        rsvp.left_at = datetime.now(UTC)
        await db.flush()
        await promote(db, event)
    return event


# ---------------------------------------------------------------- listing
@dataclass(frozen=True, slots=True)
class SummaryRow:
    event: Event
    host: Person
    going_units: int
    waitlist_count: int
    my_rsvp: RsvpView | None


def start_of_local_today(now: datetime) -> datetime:
    local = now.astimezone(LOCAL_TZ)
    return datetime.combine(local.date(), time.min, tzinfo=LOCAL_TZ).astimezone(UTC)


def encode_cursor(starts_at: datetime, event_id: UUID) -> str:
    raw = json.dumps([starts_at.astimezone(UTC).isoformat(), str(event_id)]).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    """422 validation_failed for anything that is not a cursor we issued."""
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        when, ident = json.loads(raw)
        starts_at = datetime.fromisoformat(str(when))
        if starts_at.tzinfo is None:
            raise ValueError("naive timestamp")
        return starts_at, UUID(str(ident))
    except (binascii.Error, ValueError, TypeError) as exc:
        raise ApiError(422, "validation_failed", "Invalid cursor.") from exc


async def list_page(
    db: AsyncSession, caller: Caller, scope: Scope, cursor: str | None, limit: int
) -> tuple[list[SummaryRow], str | None]:
    """listEvents: upcoming ascending from local midnight today, past descending; keyset paging on
    (starts_at, id) so concurrent inserts never shift a page. Cancelled events are in neither
    scope (SPEC v0.19 B9); filtering in SQL keeps pages full."""
    boundary = start_of_local_today(datetime.now(UTC))
    going = func.coalesce(func.sum(case((Rsvp.status == "going", 1 + Rsvp.guests), else_=0)), 0)
    waiting = func.count(case((Rsvp.status == "waitlist", 1)))
    counts = (
        select(Rsvp.event_id, going.label("going"), waiting.label("waiting"))
        .group_by(Rsvp.event_id)
        .subquery()
    )
    stmt = (
        select(
            Event,
            User.display_name,
            active_clause(User),
            func.coalesce(counts.c.going, 0),
            func.coalesce(counts.c.waiting, 0),
        )
        .join(User, User.id == Event.host_id)
        .outerjoin(counts, counts.c.event_id == Event.id)
        .where(isolation.events_in(caller), Event.cancelled_at.is_(None))
    )
    if scope == "upcoming":
        stmt = stmt.where(Event.starts_at >= boundary).order_by(Event.starts_at, Event.id)
    else:
        stmt = stmt.where(Event.starts_at < boundary).order_by(
            Event.starts_at.desc(), Event.id.desc()
        )
    if cursor is not None:
        after_at, after_id = decode_cursor(cursor)
        key = func.row(Event.starts_at, Event.id)
        bound = func.row(after_at, after_id)
        stmt = stmt.where(key > bound if scope == "upcoming" else key < bound)
    rows = list(await db.execute(stmt.limit(limit + 1)))
    more = len(rows) > limit
    rows = rows[:limit]

    mine: dict[UUID, RsvpView] = {}
    if rows:
        me = await _person(db, caller.user_id)
        found = await db.execute(
            select(Rsvp).where(
                Rsvp.user_id == caller.user_id,
                Rsvp.event_id.in_([r[0].id for r in rows]),
                Rsvp.status != "left",
            )
        )
        for r in found.scalars():
            mine[r.event_id] = RsvpView(
                user=me, guests=r.guests, status=_status(r.status),
                joined_at=r.joined_at, left_at=r.left_at,
            )  # fmt: skip

    page = [
        SummaryRow(
            event=ev,
            host=Person(id=ev.host_id, display_name=name, active=bool(active)),
            going_units=int(g),
            waitlist_count=int(w),
            my_rsvp=mine.get(ev.id),
        )
        for ev, name, active, g, w in rows
    ]
    last = page[-1].event if page else None
    return page, (encode_cursor(last.starts_at, last.id) if more and last else None)
