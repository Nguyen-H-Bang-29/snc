"""Serve the SvelteKit static build from the API process (SPEC v0.11 §7).

- Real files are served as they are; any other non-API path gets ``200.html`` (adapter-static's
  SPA fallback), so client-side routes like ``/events/<id>`` survive a reload.
- ``/_app/immutable/*`` is content-hashed by Vite: ``Cache-Control: public, max-age=31536000,
  immutable`` (RFC 8246). Everything else ``no-cache`` (revalidate each time), so a deploy is
  picked up on the next navigation.
- Unknown ``/api/...`` paths still get the API's 404 problem document, never the HTML shell.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from snc.errors import problem_response

FALLBACK: Final = "200.html"
IMMUTABLE_PREFIX: Final = "_app/immutable/"
IMMUTABLE: Final = "public, max-age=31536000, immutable"
REVALIDATE: Final = "no-cache"


class SpaFiles(StaticFiles):
    def __init__(self, directory: Path, api_prefix: str) -> None:
        if not (directory / FALLBACK).is_file():
            raise ValueError(
                f"SPA build at {directory} has no {FALLBACK} (adapter-static fallback)"
            )
        super().__init__(directory=directory)
        self._api_prefix = api_prefix

    async def get_response(self, path: str, scope: Scope) -> Response:
        request_path = str(scope.get("path", ""))
        if request_path == self._api_prefix or request_path.startswith(self._api_prefix + "/"):
            return problem_response(404, "not_found")
        try:
            response = await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            response = await super().get_response(FALLBACK, scope)
            path = FALLBACK
        response.headers["Cache-Control"] = (
            IMMUTABLE if path.startswith(IMMUTABLE_PREFIX) else REVALIDATE
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response
