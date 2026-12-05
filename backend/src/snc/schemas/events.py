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

DEFAULT_ACTIVITY = "Cầu lông"


class EventCreate(RequestModel):
    title: Title
    activity: Activity = DEFAULT_ACTIVITY
    starts_at: Timestamp
    ends_at: Timestamp | None = None
    location: Location
    capacity: Capacity | None = None
    rsvp_cutoff: Timestamp | None = None
    notes: Notes = ""

    @model_validator(mode="after")
    def _check_times(self) -> Self:
        if self.ends_at is not None and self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be after starts_at")
        if self.rsvp_cutoff is not None and self.rsvp_cutoff > self.starts_at:
            raise ValueError("rsvp_cutoff must be at or before starts_at")
        return self


class EventPatch(RequestModel):
    """Partial update. Cross-field time rules are checked against the merged row in the service,
    since e.g. only ``ends_at`` may be sent. Non-nullable fields reject explicit null."""

    title: Title | None = None
    activity: Activity | None = None
    starts_at: Timestamp | None = None
    ends_at: Timestamp | None = None
    location: Location | None = None
    capacity: Capacity | None = None
    rsvp_cutoff: Timestamp | None = None
    notes: Notes | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        nullable = {"ends_at", "capacity", "rsvp_cutoff"}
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
    late_leave: bool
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


class Event(EventSummary):
    rsvp_cutoff: Timestamp | None
    notes: str
    created_at: Timestamp
    updated_at: Timestamp
    roster: list[Rsvp]
