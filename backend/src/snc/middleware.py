"""CSRF defence (SPEC §6): every API mutation must carry ``Content-Type: application/json``.

A cross-site HTML form can only send ``application/x-www-form-urlencoded``,
``multipart/form-data`` or ``text/plain`` without a CORS preflight, and we serve no CORS
headers, so requiring JSON blocks simple-request CSRF. ``SameSite=Lax`` on the session cookie
is the second layer. See OWASP CSRF Cheat Sheet, "Custom request headers / content type".

Pure ASGI (not ``BaseHTTPMiddleware``) so it adds no task/streaming overhead.
"""

from __future__ import annotations

from typing import Final

from starlette.types import ASGIApp, Receive, Scope, Send

from snc.errors import problem_response

_MUTATING: Final = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _is_json(content_type: bytes | None) -> bool:
    if content_type is None:
        return False
    media_type = content_type.split(b";", 1)[0].strip().lower()
    return media_type == b"application/json"


class RequireJsonForMutations:
    """Reject mutating requests under ``prefix`` whose media type is not application/json (415)."""

    def __init__(self, app: ASGIApp, prefix: str) -> None:
        self.app = app
        self.prefix = prefix

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] == "http"
            and scope["method"] in _MUTATING
            and str(scope["path"]).startswith(self.prefix)
        ):
            headers: list[tuple[bytes, bytes]] = scope["headers"]
            content_type = next((v for k, v in headers if k == b"content-type"), None)
            if not _is_json(content_type):
                response = problem_response(
                    415,
                    "unsupported_media_type",
                    "Mutations require Content-Type: application/json.",
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
