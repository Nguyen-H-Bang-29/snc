"""Shared router helpers."""

from __future__ import annotations

from typing import Annotated, NoReturn

from fastapi import Query

from snc.errors import ApiError

Cursor = Annotated[str | None, Query(description="Opaque cursor from next_cursor.")]
Limit = Annotated[int, Query(ge=1, le=100)]


def not_implemented() -> NoReturn:
    """Scaffold placeholder. Every call site must be replaced before release."""
    raise ApiError(501, "not_implemented", "Endpoint scaffolded but not implemented yet.")
