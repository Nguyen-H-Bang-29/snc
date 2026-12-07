"""Gatherings and RSVPs (openapi.yaml tag: events)."""

from __future__ import annotations

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from snc.schemas.common import RequestModel, ResponseModel, Timestamp, UserRef

Title = Annotated[str, Field(min_length=1, max_length=100)]
Activity = Annotated[str, Field(min_length=1, max_length=50)]
Location = Annotated[str, Field(min_length=1, max_length=200)]
Capacity = Annotated[int, Field(ge=1, le=1000)]
Notes = Annotated[str, Field(max_length=2000)]
RsvpStatus = Literal["going", "waitlist", "left"]
RepeatWeeks = Literal[0, 4, 8, 12]

DEFAULT_ACTIVITY = "Cầu lông"


class EventCreate(RequestModel):
    title: Title
    activity: Activity = DEFAULT_ACTIVITY
    starts_at: Timestamp
    # Optional end (SPEC v0.22 §4 End time); the bounds are checked in snc.events.
    ends_at: Timestamp | None = None
    location: Location
    capacity: Capacity | None = None
    notes: Notes = ""
    # Extra weekly copies (+7 days, same local wall-clock time and duration), created atomically
    # with this event, all in one new series (SPEC §4 Series).
    repeat_weeks: RepeatWeeks = 0


class RepeatRequest(RequestModel):
    """repeatEvent body (SPEC §4 Series); optional, ``{}`` means one week."""

    weeks: Annotated[int, Field(ge=1, le=12)] = 1


class EventPatch(RequestModel):
    """Partial update of one event. Non-nullable fields reject explicit null; ``ends_at: null``
    clears the end, which differs from leaving it out (SPEC v0.22 §4 End time)."""

    title: Title | None = None
    activity: Activity | None = None
    starts_at: Timestamp | None = None
    ends_at: Timestamp | None = None
    location: Location | None = None
    capacity: Capacity | None = None
    notes: Notes | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        nullable = {"capacity", "ends_at"}
        for name in self.model_fields_set - nullable:
            if getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class RsvpPut(RequestModel):
    guests: Annotated[int, Field(ge=0, le=20)]


class Rsvp(ResponseModel):
    user: UserRef
    guests: Annotated[int, Field(ge=0)]
    units: Annotated[int, Field(ge=1)]
    status: RsvpStatus
    joined_at: Timestamp
    left_at: Timestamp | None


class EventSummary(ResponseModel):
    id: UUID
    host: UserRef
    title: str
    activity: str
    starts_at: Timestamp
    ends_at: Timestamp | None
    location: str
    capacity: int | None
    going_units: Annotated[int, Field(ge=0)]
    waitlist_count: Annotated[int, Field(ge=0)]
    cancelled_at: Timestamp | None
    my_rsvp: Rsvp | None
    series_id: UUID | None


class Event(EventSummary):
    notes: str
    created_at: Timestamp
    updated_at: Timestamp
    roster: list[Rsvp]
