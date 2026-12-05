"""RFC 9457 problem details (``application/problem+json``) for every error response.

The ``code`` member is the machine-readable discriminator from ``ProblemCode`` in openapi.yaml.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from http import HTTPStatus
from typing import Final, Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

PROBLEM_JSON: Final = "application/problem+json"

ProblemCode = Literal[
    "unauthenticated",
    "forbidden",
    "not_found",
    "validation_failed",
    "unsupported_media_type",
    "rate_limited",
    "otp_invalid",
    "invite_invalid",
    "invite_redeemed",
    "cannot_invite",
    "cannot_cut_root",
    "event_cancelled",
    "guests_exceed_capacity",
    "bill_locked",
    "bill_voided",
    "creditor_share_immutable",
    "creditor_no_bank",
    "not_share_party",
]

# Scaffolding-only status for unimplemented handlers. Not in the contract; must be gone
# before any release (tests/test_contract.py lists the stubs still pending).
NotImplementedCode = Literal["not_implemented"]

_DEFAULT_CODE: Final[dict[int, ProblemCode]] = {
    401: "unauthenticated",
    403: "forbidden",
    404: "not_found",
    405: "not_found",
    415: "unsupported_media_type",
    422: "validation_failed",
    429: "rate_limited",
}

Loc = Sequence[str | int]


class ApiError(Exception):
    """Domain error rendered as a problem document.

    Raise from handlers/services: ``raise ApiError(409, "bill_locked")``.
    """

    def __init__(
        self,
        status: int,
        code: ProblemCode | NotImplementedCode,
        detail: str | None = None,
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.detail = detail
        self.headers = headers


def problem_response(
    status: int,
    code: str,
    detail: str | None = None,
    *,
    errors: list[dict[str, object]] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """Build a problem+json response. ``title`` is the HTTP reason phrase."""
    body: dict[str, object] = {
        "type": "about:blank",
        "title": HTTPStatus(status).phrase,
        "status": status,
        "code": code,
    }
    if detail is not None:
        body["detail"] = detail
    if errors is not None:
        body["errors"] = errors
    return JSONResponse(body, status_code=status, media_type=PROBLEM_JSON, headers=headers)


def _field_errors(exc: RequestValidationError) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    for err in exc.errors():
        loc: Loc = err.get("loc", ())
        out.append({"loc": list(loc), "msg": str(err.get("msg", ""))})
    return out


async def _on_api_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ApiError)  # noqa: S101 - registered for ApiError only
    return problem_response(exc.status, exc.code, exc.detail, headers=exc.headers)


async def _on_validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101
    return problem_response(422, "validation_failed", errors=_field_errors(exc))


async def _on_http_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)  # noqa: S101
    code = _DEFAULT_CODE.get(exc.status_code, "not_found")
    return problem_response(exc.status_code, code, exc.detail or None, headers=exc.headers)


def install_error_handlers(app: FastAPI) -> None:
    """Route every error path (domain, validation, routing) through problem+json."""
    app.add_exception_handler(ApiError, _on_api_error)
    app.add_exception_handler(RequestValidationError, _on_validation_error)
    app.add_exception_handler(StarletteHTTPException, _on_http_error)
