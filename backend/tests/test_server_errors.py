"""5xx contract (SPEC §6, openapi v0.4.1): every failure is problem+json with no internals;
dependency outages are 503 with Retry-After. No Docker needed."""

from __future__ import annotations

from collections.abc import AsyncIterator

import psycopg
import psycopg.errors
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import exc as sa_exc

from snc.db import DbSession, get_session
from snc.errors import is_transient_db_error
from snc.mail.contract import EmailDeliveryError
from snc.mail.deps import delivery_problem
from snc.main import create_app
from snc.settings import SESSION_COOKIE
from tests.conftest import make_settings

PROBLEM = "application/problem+json"
# Nothing listens on port 1: connecting fails fast with "connection refused".
UNREACHABLE_DB = "postgresql+psycopg://snc:x@127.0.0.1:1/snc"


@pytest.fixture
def boom_app() -> FastAPI:
    app = create_app(make_settings(UNREACHABLE_DB))

    @app.get("/api/__boom")
    async def boom() -> None:  # pyright: ignore[reportUnusedFunction]  # registered by decorator
        raise RuntimeError("secret internals: password=hunter2")

    return app


@pytest.fixture
async def raw_client(boom_app: FastAPI) -> AsyncIterator[AsyncClient]:
    """raise_app_exceptions=False: Starlette re-raises after sending the 500 (so the server logs
    the traceback); the client must see the response instead of the exception."""
    transport = ASGITransport(app=boom_app, raise_app_exceptions=False)
    async with (
        boom_app.router.lifespan_context(boom_app),
        AsyncClient(transport=transport, base_url="https://snc.test") as c,
    ):
        yield c


async def test_unhandled_exception_is_500_problem_without_internals(
    raw_client: AsyncClient,
) -> None:
    resp = await raw_client.get("/api/__boom")

    assert resp.status_code == 500
    assert resp.headers["content-type"] == PROBLEM
    body = resp.json()
    assert body["code"] == "internal_error"
    assert body["status"] == 500
    assert "hunter2" not in resp.text
    assert "RuntimeError" not in resp.text


async def test_database_down_is_503_with_retry_after(raw_client: AsyncClient) -> None:
    raw_client.cookies.set(SESSION_COOKIE, "any-token", domain="snc.test")

    resp = await raw_client.get("/api/tree")  # auth dependency queries the DB

    assert resp.status_code == 503
    assert resp.headers["content-type"] == PROBLEM
    assert resp.json()["code"] == "service_unavailable"
    assert int(resp.headers["retry-after"]) > 0
    assert "127.0.0.1" not in resp.text


# ---------------------------------------------------------------- classification
def _wrapped(orig: Exception, *, invalidated: bool = False) -> sa_exc.DBAPIError:
    """Wrap like SQLAlchemy does: psycopg.OperationalError → sa_exc.OperationalError, etc."""
    err = sa_exc.DBAPIError.instance(
        "SELECT 1", {}, orig, psycopg.Error, connection_invalidated=invalidated
    )
    assert isinstance(err, sa_exc.DBAPIError)
    return err


@pytest.mark.parametrize(
    ("orig", "transient"),
    [
        (psycopg.OperationalError("connection refused"), True),  # no SQLSTATE: client-side
        (psycopg.errors.ConnectionFailure(), True),  # 08006
        (psycopg.errors.TooManyConnections(), True),  # 53300
        (psycopg.errors.AdminShutdown(), True),  # 57P01
        (psycopg.errors.CannotConnectNow(), True),  # 57P03
        (psycopg.errors.QueryCanceled(), True),  # 57014 statement_timeout
        (psycopg.errors.SerializationFailure(), False),  # 40001: a bug to fix, not an outage
        (psycopg.errors.UniqueViolation(), False),  # 23505
        (psycopg.errors.UndefinedTable(), False),  # 42P01
        (psycopg.ProgrammingError("can't adapt type"), False),  # client-side bug, no SQLSTATE
        (psycopg.DataError("bad value"), False),  # client-side bug, no SQLSTATE
    ],
)
def test_db_errors_are_classified_by_sqlstate_class(orig: Exception, transient: bool) -> None:
    assert is_transient_db_error(_wrapped(orig)) is transient


def test_pool_timeout_is_transient() -> None:
    assert is_transient_db_error(sa_exc.TimeoutError("QueuePool limit reached")) is True


def test_invalidated_connection_is_transient() -> None:
    err = _wrapped(psycopg.errors.UniqueViolation(), invalidated=True)

    assert is_transient_db_error(err) is True


def test_non_db_error_is_not_transient() -> None:
    assert is_transient_db_error(ValueError("x")) is False


# ---------------------------------------------------------------- email delivery (SPEC §4 OTP)
def test_transient_delivery_failure_maps_to_email_unavailable() -> None:
    problem = delivery_problem(EmailDeliveryError("relay down", permanent=False))

    assert problem is not None
    assert (problem.status, problem.code) == (503, "email_unavailable")
    assert problem.headers is not None
    assert int(problem.headers["Retry-After"]) > 0


def test_permanent_delivery_failure_is_silent() -> None:
    # 550 unknown mailbox → caller still answers 204, so account existence never leaks.
    assert delivery_problem(EmailDeliveryError("550", permanent=True)) is None


async def test_commit_failure_is_reported_not_swallowed(boom_app: FastAPI) -> None:
    """The per-request transaction commits in get_session's teardown. That teardown must run
    before the response is sent, or a failed COMMIT reaches the client as a 2xx for a write
    that never happened."""

    async def _commit_fails() -> AsyncIterator[object]:
        yield object()
        raise _wrapped(psycopg.OperationalError("server closed the connection unexpectedly"))

    @boom_app.post("/api/__write", status_code=204)
    async def write(db: DbSession) -> None:  # pyright: ignore[reportUnusedFunction]
        del db

    boom_app.dependency_overrides[get_session] = _commit_fails
    transport = ASGITransport(app=boom_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="https://snc.test") as c:
        resp = await c.post("/api/__write", json={})

    assert resp.status_code == 503
    assert resp.json()["code"] == "service_unavailable"
