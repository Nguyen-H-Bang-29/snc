"""Shared router helpers."""

from __future__ import annotations

from typing import Annotated, NoReturn

from fastapi import Depends, Query, Request

from snc.errors import ApiError
from snc.settings import Settings

Cursor = Annotated[str | None, Query(description="Opaque cursor from next_cursor.")]
Limit = Annotated[int, Query(ge=1, le=100)]


def not_implemented() -> NoReturn:
    """Scaffold placeholder. Every call site must be replaced before release."""
    raise ApiError(501, "not_implemented", "Endpoint scaffolded but not implemented yet.")


def _app_settings(request: Request) -> Settings:
    """The settings the app was built with (not the env singleton), so tests can vary them."""
    settings: Settings = request.app.state.settings
    return settings


AppSettings = Annotated[Settings, Depends(_app_settings)]
