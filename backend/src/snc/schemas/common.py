"""Shared wire types (openapi.yaml ``components.schemas`` primitives)."""

from __future__ import annotations

import unicodedata
from datetime import UTC, datetime
from typing import Annotated, Final, cast
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    Strict,
    model_validator,
)

VND_MAX: Final = 1_000_000_000_000


def _require_aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("timestamp must include a UTC offset")
    return value


def _to_utc_iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


# Strict(False): RequestModel is strict, and FastAPI validates the *parsed* JSON (a dict) in
# Python mode, where strict datetime/UUID fields reject the ISO strings JSON carries. Only
# model_validate_json would accept them, which is why schema-level tests did not catch it.
Timestamp = Annotated[
    datetime,
    Strict(False),
    AfterValidator(_require_aware),
    PlainSerializer(_to_utc_iso, return_type=str),
]
"""RFC 3339 date-time; naive input is rejected, output is always UTC (``+00:00``)."""

WireUuid = Annotated[UUID, Strict(False)]
"""A UUID read from a JSON body (see the note on ``Timestamp``)."""

Vnd = Annotated[int, Field(ge=0, le=VND_MAX)]
"""Integer VND. Never a float (SPEC §4 *Money*)."""

DisplayName = Annotated[str, Field(min_length=1, max_length=40)]


def nfc_deep(value: object) -> object:
    """Unicode NFC for every string in a parsed JSON value.

    Vietnamese can arrive decomposed (NFD: Unikey "Unicode tổ hợp", some macOS/iOS input), e.g.
    "ễ" as e + U+0302 + U+0303. Without this, two names that look identical compare unequal, sort
    apart and use more of a length limit (UAX #15, https://unicode.org/reports/tr15/). Runs before
    field validation, so limits count composed characters. Passwords are NFKC'd later anyway, and
    NFKC(NFC(x)) = NFKC(x).
    """
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, dict):
        return {k: nfc_deep(v) for k, v in cast("dict[object, object]", value).items()}
    if isinstance(value, list):
        return [nfc_deep(v) for v in cast("list[object]", value)]
    return value


class RequestModel(BaseModel):
    """Inbound bodies: unknown keys rejected (``additionalProperties: false``), strict types,
    every string NFC-normalised (``nfc_deep``)."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True, strict=True)

    @model_validator(mode="before")
    @classmethod
    def _nfc(cls, data: object) -> object:
        return nfc_deep(data)


class ResponseModel(BaseModel):
    """Outbound bodies; immutable once built."""

    model_config = ConfigDict(frozen=True)


class EmptyBody(RequestModel):
    """``{}`` body required on mutations that carry no data (CSRF content-type rule)."""


class UserRef(ResponseModel):
    id: UUID
    display_name: str
    active: bool


class Page[T](ResponseModel):
    """Keyset-paginated list: ``?cursor=<opaque>&limit=<1..100>``."""

    items: list[T]
    next_cursor: str | None
