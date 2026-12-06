"""Dev-only static mount for the local media store, with the headers the prod edge gives."""

from __future__ import annotations

from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from snc.media import CACHE_CONTROL


class MediaFiles(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        resp = await super().get_response(path, scope)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        if resp.status_code == 200:
            resp.headers["Cache-Control"] = CACHE_CONTROL
        return resp
