"""RFC 9457 problem details (``application/problem+json``) for every error response.

The ``code`` member is the machine-readable discriminator from ``ProblemCode`` in openapi.yaml.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from http import HTTPStatus
from typing import Final, Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import exc as sa_exc
from starlette.exceptions import HTTPException as StarletteHTTPException

_log = logging.getLogger(__name__)

PROBLEM_JSON: Final = "application/problem+json"

ProblemCode = Literal[
    "unauthenticated",
    "forbidden",
    "not_found",
    "validation_failed",
    "unsupported_media_type",
    "payload_too_large",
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
    "creditor_no_payment",
    "payment_method_in_use",
    "not_share_party",
    "internal_error",
    "service_unavailable",
    "email_unavailable",
    "credentials_invalid",
    "email_taken",
    "reset_invalid",
    "impersonation_forbidden",
    "not_impersonating",
    "qr_not_found",
]

# Scaffolding-only status for unimplemented handlers. Not in the contract; must be gone
# before any release (tests/test_contract.py lists the stubs still pending).
NotImplementedCode = Literal["not_implemented"]

_DEFAULT_CODE: Final[dict[int, ProblemCode]] = {
    401: "unauthenticated",
    403: "forbidden",
    404: "not_found",
    405: "not_found",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_failed",
    429: "rate_limited",
}

Loc = Sequence[str | int]

# Retry-After hint (seconds, RFC 9110 §10.2.3): a DB blip (failover, restart) clears quickly.
# The email 503 computes its own from snc.mail.health.
DB_RETRY_AFTER_SECONDS: Final = 5

# SQLSTATE classes that mean "the database is unavailable", not "this request is wrong"
# (PostgreSQL Appendix A, https://www.postgresql.org/docs/16/errcodes-appendix.html):
# 08 connection exception · 53 insufficient resources (e.g. too_many_connections)
# · 57 operator intervention (admin_shutdown, cannot_connect_now, query_canceled by timeout).
_TRANSIENT_SQLSTATE_CLASSES: Final = ("08", "53", "57")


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


def is_transient_db_error(exc: BaseException) -> bool:
    """True if ``exc`` means the database is unreachable or overloaded (→ 503), as opposed to a
    bug or constraint violation (→ 500).

    An ``OperationalError`` without a SQLSTATE never reached the server (connect refused, DNS,
    socket reset). Other SQLSTATE-less driver errors (can't adapt a type, cursor misuse) are
    client-side bugs, so they stay 500. Serialization failures (40001) are deliberately *not*
    transient here: a handler that can hit one must retry its own transaction; surfacing it as
    503 would hide the bug.
    """
    if isinstance(exc, sa_exc.TimeoutError):  # connection pool exhausted
        return True
    if not isinstance(exc, sa_exc.DBAPIError):
        return False
    if exc.connection_invalidated:
        return True
    sqlstate: object = getattr(exc.orig, "sqlstate", None)
    if sqlstate is None:
        return isinstance(exc, sa_exc.OperationalError)
    return isinstance(sqlstate, str) and sqlstate.startswith(_TRANSIENT_SQLSTATE_CLASSES)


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


async def _on_db_error(_: Request, exc: Exception) -> JSONResponse:
    if not is_transient_db_error(exc):
        # Re-raise: ServerErrorMiddleware renders it via _on_unhandled and the server logs the
        # traceback, so every 500 takes one path.
        raise exc
    # No exc_info: a DB outage would otherwise flood the log with identical tracebacks.
    _log.warning("database unavailable: %s", type(exc).__name__)
    return problem_response(
        503,
        "service_unavailable",
        "A dependency is temporarily unavailable.",
        headers={"Retry-After": str(DB_RETRY_AFTER_SECONDS)},
    )


async def _on_unhandled(_: Request, exc: Exception) -> JSONResponse:
    # Starlette re-raises after this response is sent, so the ASGI server logs the traceback.
    # The body names nothing from ``exc``: messages can carry SQL, paths or secrets.
    del exc
    return problem_response(500, "internal_error")


def install_error_handlers(app: FastAPI) -> None:
    """Route every error path (domain, validation, routing, DB outage, crash) through
    problem+json. The ``Exception`` handler runs in ServerErrorMiddleware, which only uses it
    when the app is built with ``debug=False`` (see snc.main)."""
    app.add_exception_handler(ApiError, _on_api_error)
    app.add_exception_handler(RequestValidationError, _on_validation_error)
    app.add_exception_handler(StarletteHTTPException, _on_http_error)
    app.add_exception_handler(sa_exc.DBAPIError, _on_db_error)
    app.add_exception_handler(sa_exc.TimeoutError, _on_db_error)
    app.add_exception_handler(Exception, _on_unhandled)
