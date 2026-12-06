"""CSRF defence (SPEC §6): every API mutation must carry ``Content-Type: application/json``.

A cross-site HTML form can only send ``application/x-www-form-urlencoded``,
``multipart/form-data`` or ``text/plain`` without a CORS preflight, and we serve no CORS
headers, so requiring JSON blocks simple-request CSRF. ``SameSite=Lax`` on the session cookie
is the second layer. See OWASP CSRF Cheat Sheet, "Custom request headers / content type".

Sole exception (SPEC v0.5): ``PUT /me/pay-qr`` takes a raw ``image/png`` or ``image/jpeg`` body.
Neither is a CORS-safelisted request content type (Fetch Standard,
https://fetch.spec.whatwg.org/#cors-safelisted-request-header), so a cross-site request still
needs a preflight, which fails without CORS: the same defence holds.

Pure ASGI (not ``BaseHTTPMiddleware``) so it adds no task/streaming overhead.
"""

from __future__ import annotations

from typing import Final

from starlette.types import ASGIApp, Receive, Scope, Send

from snc.errors import problem_response

_MUTATING: Final = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_JSON: Final = frozenset({b"application/json"})
_IMAGES: Final = frozenset({b"image/png", b"image/jpeg"})
# (method, path below the prefix) → media types accepted instead of JSON.
_EXCEPTIONS: Final[dict[tuple[str, str], frozenset[bytes]]] = {("PUT", "/me/pay-qr"): _IMAGES}


def _media_type(content_type: bytes | None) -> bytes | None:
    if content_type is None:
        return None
    return content_type.split(b";", 1)[0].strip().lower()


class RequireJsonForMutations:
    """Reject mutating requests under ``prefix`` whose media type is not application/json (415),
    except the raw-upload routes in ``_EXCEPTIONS``, which accept only their own types."""

    def __init__(self, app: ASGIApp, prefix: str) -> None:
        self.app = app
        self.prefix = prefix

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = str(scope.get("path", ""))
        if (
            scope["type"] == "http"
            and scope["method"] in _MUTATING
            and path.startswith(self.prefix)
        ):
            allowed = _EXCEPTIONS.get((scope["method"], path.removeprefix(self.prefix)), _JSON)
            headers: list[tuple[bytes, bytes]] = scope["headers"]
            content_type = next((v for k, v in headers if k == b"content-type"), None)
            if _media_type(content_type) not in allowed:
                expected = " or ".join(sorted(t.decode() for t in allowed))
                response = problem_response(
                    415,
                    "unsupported_media_type",
                    f"This request requires Content-Type: {expected}.",
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
