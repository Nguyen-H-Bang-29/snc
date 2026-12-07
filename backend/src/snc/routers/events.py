"""events: gatherings and RSVPs (SPEC §3 B1-B9)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter
from fastapi.responses import Response

from snc import events, ics, isolation
from snc.auth import CurrentUser
from snc.db import DbSession
from snc.routers._common import AppSettings, Cursor, Limit
from snc.schemas.common import Page, UserRef
from snc.schemas.events import (
    Event,
    EventCreate,
    EventPatch,
    EventSummary,
    RepeatRequest,
    Rsvp,
    RsvpPut,
)

router = APIRouter(tags=["events"])


def _ref(p: events.Person) -> UserRef:
    return UserRef(id=p.id, display_name=p.display_name, active=p.active)


def _rsvp(r: events.RsvpView) -> Rsvp:
    return Rsvp(
        user=_ref(r.user),
        guests=r.guests,
        units=r.units,
        status=r.status,
        joined_at=r.joined_at,
        left_at=r.left_at,
    )


def _event(v: events.EventView) -> Event:
    e = v.event
    return Event(
        id=e.id,
        host=_ref(v.host),
        title=e.title,
        activity=e.activity,
        starts_at=e.starts_at,
        ends_at=e.ends_at,
        location=e.location,
        capacity=e.capacity,
        going_units=v.going_units,
        waitlist_count=v.waitlist_count,
        cancelled_at=e.cancelled_at,
        my_rsvp=None if v.my_rsvp is None else _rsvp(v.my_rsvp),
        series_id=e.series_id,
        notes=e.notes,
        created_at=e.created_at,
        updated_at=e.updated_at,
        roster=[_rsvp(r) for r in v.roster],
    )


@router.get("/events", operation_id="listEvents")
async def list_events(
    me: CurrentUser,
    db: DbSession,
    scope: Literal["upcoming", "past"] = "upcoming",
    cursor: Cursor = None,
    limit: Limit = 20,
) -> Page[EventSummary]:
    """upcoming: starts_at >= start of today in Asia/Ho_Chi_Minh (SPEC v0.8), ascending."""
    rows, next_cursor = await events.list_page(db, me, scope, cursor, limit)
    return Page[EventSummary](
        items=[
            EventSummary(
                id=r.event.id,
                host=_ref(r.host),
                title=r.event.title,
                activity=r.event.activity,
                starts_at=r.event.starts_at,
                ends_at=r.event.ends_at,
                location=r.event.location,
                capacity=r.event.capacity,
                going_units=r.going_units,
                waitlist_count=r.waitlist_count,
                cancelled_at=r.event.cancelled_at,
                my_rsvp=None if r.my_rsvp is None else _rsvp(r.my_rsvp),
                series_id=r.event.series_id,
            )
            for r in rows
        ],
        next_cursor=next_cursor,
    )


@router.post("/events", operation_id="createEvent", status_code=201)
async def create_event(
    body: EventCreate, me: CurrentUser, db: DbSession, response: Response
) -> Event:
    event = await events.create(
        db,
        me,
        events.EventFields(
            title=body.title,
            activity=body.activity,
            starts_at=body.starts_at,
            ends_at=body.ends_at,
            location=body.location,
            capacity=body.capacity,
            notes=body.notes,
        ),
        repeat_weeks=body.repeat_weeks,
    )
    response.headers["Location"] = f"/api/events/{event.id}"
    return _event(await events.view(db, event, me))


@router.get("/events/{id}", operation_id="getEvent")
async def get_event(id: UUID, me: CurrentUser, db: DbSession) -> Event:
    return _event(await events.view(db, await isolation.event(db, me, id), me))


@router.patch("/events/{id}", operation_id="updateEvent")
async def update_event(
    id: UUID,
    body: EventPatch,
    me: CurrentUser,
    db: DbSession,
    scope: events.EditScope = "this",
) -> Event:
    changes = {name: getattr(body, name) for name in body.model_fields_set}
    event = await events.update(db, me, id, changes, scope=scope)
    return _event(await events.view(db, event, me))


@router.post("/events/{id}/cancel", operation_id="cancelEvent")
async def cancel_event(
    id: UUID, me: CurrentUser, db: DbSession, scope: events.EditScope = "this"
) -> Event:
    return _event(await events.view(db, await events.cancel(db, me, id, scope=scope), me))


@router.post("/events/{id}/repeat", operation_id="repeatEvent", status_code=201)
async def repeat_event(
    id: UUID,
    me: CurrentUser,
    db: DbSession,
    response: Response,
    body: RepeatRequest | None = None,
) -> Event:
    event = await events.repeat(db, me, id, weeks=(body or RepeatRequest()).weeks)
    response.headers["Location"] = f"/api/events/{event.id}"
    return _event(await events.view(db, event, me))


@router.get(
    "/events/{id}/ics",
    operation_id="getEventIcs",
    response_class=Response,
    responses={200: {"content": {"text/calendar": {"schema": {"type": "string"}}}}},
)
async def get_event_ics(
    id: UUID, me: CurrentUser, db: DbSession, settings: AppSettings
) -> Response:
    event = await isolation.event(db, me, id)
    base = settings.public_base_url.rstrip("/")
    body = ics.render(
        event,
        uid_domain=urlsplit(base).hostname or "snc.local",
        url=f"{base}/events/{event.id}",
        now=datetime.now(UTC),
    )
    return Response(
        content=body.encode(),
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="snc-{event.id}.ics"'},
    )


@router.put("/events/{id}/rsvp", operation_id="joinEvent")
async def join_event(
    id: UUID,
    body: RsvpPut,
    me: CurrentUser,
    db: DbSession,
) -> Event:
    event = await events.join(db, me, id, body.guests)
    return _event(await events.view(db, event, me))


@router.delete("/events/{id}/rsvp", operation_id="leaveEvent")
async def leave_event(id: UUID, me: CurrentUser, db: DbSession) -> Event:
    return _event(await events.view(db, await events.leave(db, me, id), me))
