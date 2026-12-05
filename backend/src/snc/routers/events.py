"""events: gatherings and RSVPs."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from fastapi.responses import Response

from snc.auth import CurrentUser
from snc.db import DbSession
from snc.routers._common import Cursor, Limit, not_implemented
from snc.schemas.common import Page
from snc.schemas.events import Event, EventCreate, EventPatch, EventSummary, RsvpPut

router = APIRouter(tags=["events"])


@router.get("/events", operation_id="listEvents")
async def list_events(
    me: CurrentUser,
    db: DbSession,
    scope: Literal["upcoming", "past"] = "upcoming",
    cursor: Cursor = None,
    limit: Limit = 20,
) -> Page[EventSummary]:
    """upcoming: starts_at >= start of today in Asia/Ho_Chi_Minh (SPEC v0.8), ascending."""
    not_implemented()


@router.post("/events", operation_id="createEvent", status_code=201)
async def create_event(body: EventCreate, me: CurrentUser, db: DbSession) -> Event:
    not_implemented()


@router.get("/events/{id}", operation_id="getEvent")
async def get_event(id: UUID, me: CurrentUser, db: DbSession) -> Event:
    not_implemented()


@router.patch("/events/{id}", operation_id="updateEvent")
async def update_event(
    id: UUID,
    body: EventPatch,
    me: CurrentUser,
    db: DbSession,
) -> Event:
    not_implemented()


@router.post("/events/{id}/cancel", operation_id="cancelEvent")
async def cancel_event(id: UUID, me: CurrentUser, db: DbSession) -> Event:
    not_implemented()


@router.post("/events/{id}/repeat", operation_id="repeatEvent", status_code=201)
async def repeat_event(id: UUID, me: CurrentUser, db: DbSession) -> Event:
    not_implemented()


@router.get(
    "/events/{id}/ics",
    operation_id="getEventIcs",
    response_class=Response,
    responses={200: {"content": {"text/calendar": {"schema": {"type": "string"}}}}},
)
async def get_event_ics(id: UUID, me: CurrentUser, db: DbSession) -> Response:
    not_implemented()


@router.put("/events/{id}/rsvp", operation_id="joinEvent")
async def join_event(
    id: UUID,
    body: RsvpPut,
    me: CurrentUser,
    db: DbSession,
) -> Event:
    not_implemented()


@router.delete("/events/{id}/rsvp", operation_id="leaveEvent")
async def leave_event(id: UUID, me: CurrentUser, db: DbSession) -> Event:
    not_implemented()
