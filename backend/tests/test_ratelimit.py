"""Sliding-window limits and the per-IP budget (SPEC v0.11 §4 *Per-IP limit*)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from starlette.requests import Request

from snc.client_ip import client_ip
from snc.main import create_app
from snc.ratelimit import SlidingWindow
from snc.settings import IP_LIMIT, IP_WINDOW_SECONDS
from tests.conftest import make_settings

T0 = datetime(2026, 12, 6, tzinfo=UTC)
W = timedelta(minutes=15)


# ---------------------------------------------------------------- SlidingWindow
def test_under_limit_until_full() -> None:
    lim = SlidingWindow(3, W)
    for i in range(3):
        assert lim.retry_after("k", T0) is None
        lim.record("k", T0 + timedelta(seconds=i))
    assert lim.retry_after("k", T0 + timedelta(seconds=2)) == 15 * 60 - 2


def test_window_slides() -> None:
    lim = SlidingWindow(2, W)
    lim.record("k", T0)
    lim.record("k", T0 + timedelta(minutes=10))
    assert lim.retry_after("k", T0 + timedelta(minutes=14)) == 60
    assert lim.retry_after("k", T0 + W) is None  # first event left the window


def test_keys_are_independent_and_reset_clears() -> None:
    lim = SlidingWindow(1, W)
    lim.record("a", T0)
    assert lim.retry_after("a", T0) is not None
    assert lim.retry_after("b", T0) is None
    lim.reset("a")
    assert lim.retry_after("a", T0) is None


def test_idle_keys_are_swept_past_max_keys() -> None:
    lim = SlidingWindow(1, W, max_keys=2)
    lim.record("a", T0)
    lim.record("b", T0)
    lim.record("c", T0 + W)  # a and b are stale by now: swept, not kept forever
    assert lim.retry_after("c", T0 + W) is not None
    assert lim.retry_after("a", T0 + W) is None


@pytest.mark.parametrize(("limit", "window"), [(0, W), (1, timedelta(0))])
def test_rejects_nonsense(limit: int, window: timedelta) -> None:
    with pytest.raises(ValueError, match="required"):
        SlidingWindow(limit, window)


# ---------------------------------------------------------------- client_ip
def _req(peer: str | None, headers: dict[str, str] | None = None) -> Request:
    scope: dict[str, object] = {
        "type": "http",
        "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
        "client": None if peer is None else (peer, 1234),
    }
    return Request(scope)


def test_peer_address_by_default_and_xff_ignored() -> None:
    req = _req("10.0.0.7", {"X-Forwarded-For": "1.2.3.4", "Fly-Client-IP": "5.6.7.8"})
    assert client_ip(req, "") == "10.0.0.7"


def test_fly_header_when_configured() -> None:
    assert client_ip(_req("10.0.0.7", {"Fly-Client-IP": "5.6.7.8"}), "fly-client-ip") == "5.6.7.8"


def test_fly_header_missing_falls_back_to_peer() -> None:
    assert client_ip(_req("10.0.0.7"), "fly-client-ip") == "10.0.0.7"


def test_ipv4_mapped_ipv6_is_canonicalised() -> None:
    assert client_ip(_req("::ffff:1.2.3.4"), "") == "1.2.3.4"


@pytest.mark.parametrize("peer", [None, "not-an-ip"])
def test_unknown_or_malformed_share_one_bucket(peer: str | None) -> None:
    assert client_ip(_req(peer), "") == "unknown"


# ---------------------------------------------------------------- per-IP budget over HTTP
@pytest.fixture
async def fly_client(database_url: str) -> AsyncIterator[AsyncClient]:
    app: FastAPI = create_app(make_settings(database_url, client_ip_header="fly-client-ip"))
    async with app.router.lifespan_context(app):
        yield AsyncClient(transport=ASGITransport(app=app), base_url="https://snc.test")


@pytest.mark.db
async def test_sign_in_endpoints_share_one_budget(fly_client: AsyncClient) -> None:
    ip = {"Fly-Client-IP": "203.0.113.9"}
    bad_login = {"email": "x@example.com", "password": "wrong password"}
    endpoints = [
        ("/api/auth/otp/verify", {"email": "x@example.com", "code": "12"}),  # 422, still counted
        ("/api/auth/password/signup", {"email": "x@example.com"}),
        ("/api/auth/otp/request", {"email": "not-an-email"}),
        ("/api/auth/password/login", bad_login),
    ]
    async with fly_client as c:
        for i in range(IP_LIMIT):
            path, body = endpoints[i % len(endpoints)]
            assert (await c.post(path, json=body, headers=ip)).status_code != 429

        resp = await c.post("/api/auth/otp/request", json={"email": "a@b.co"}, headers=ip)
        other = await c.post(
            "/api/auth/otp/verify",
            json={"email": "x@example.com", "code": "12"},
            headers={"Fly-Client-IP": "203.0.113.10"},
        )

    assert resp.status_code == 429
    assert resp.json()["code"] == "rate_limited"
    assert 1 <= int(resp.headers["Retry-After"]) <= IP_WINDOW_SECONDS
    assert other.status_code == 422  # another client is unaffected


@pytest.mark.db
async def test_other_endpoints_do_not_spend_the_budget(fly_client: AsyncClient) -> None:
    ip = {"Fly-Client-IP": "203.0.113.11"}
    async with fly_client as c:
        for _ in range(IP_LIMIT + 1):
            await c.get("/api/me", headers=ip)
        resp = await c.post(
            "/api/auth/otp/verify", json={"email": "x@example.com", "code": "12"}, headers=ip
        )
    assert resp.status_code == 422


# ---------------------------------------------------------------- Google optional (SPEC v0.11)
@pytest.mark.db
@pytest.mark.parametrize("path", ["/api/auth/google/start", "/api/auth/google/callback?state=s"])
async def test_google_routes_404_when_unconfigured(client: AsyncClient, path: str) -> None:
    resp = await client.get(path)
    assert resp.status_code == 404
    assert resp.json()["code"] == "not_found"
