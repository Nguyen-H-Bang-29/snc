"""Cross-cutting HTTP behaviour: problem+json, CSRF content-type guard, auth gate."""

from __future__ import annotations

from httpx import AsyncClient

PROBLEM = "application/problem+json"


async def test_mutation_without_json_content_type_is_415(client: AsyncClient) -> None:
    resp = await client.post("/api/auth/otp/request", content=b"email=a@b.c")

    assert resp.status_code == 415
    assert resp.headers["content-type"] == PROBLEM
    body = resp.json()
    assert body["code"] == "unsupported_media_type"
    assert body["status"] == 415
    assert body["type"] == "about:blank"


async def test_bodiless_mutation_still_requires_json_content_type(client: AsyncClient) -> None:
    resp = await client.post("/api/auth/logout")

    assert resp.status_code == 415


async def test_form_encoded_is_rejected_even_with_json_suffix_param(client: AsyncClient) -> None:
    resp = await client.post(
        "/api/auth/logout",
        content=b"{}",
        headers={"content-type": "text/plain; x=application/json"},
    )

    assert resp.status_code == 415


async def test_json_with_charset_passes_guard(client: AsyncClient) -> None:
    resp = await client.post(
        "/api/auth/logout",
        content=b"{}",
        headers={"content-type": "application/json; charset=utf-8"},
    )

    assert resp.status_code == 401  # reached the auth gate


async def test_safe_methods_skip_the_guard(client: AsyncClient) -> None:
    resp = await client.get("/api/me")

    assert resp.status_code == 401


async def test_missing_session_is_401_problem(client: AsyncClient) -> None:
    resp = await client.get("/api/me")

    assert resp.status_code == 401
    assert resp.headers["content-type"] == PROBLEM
    assert resp.json()["code"] == "unauthenticated"


async def test_unknown_session_token_is_401(client: AsyncClient) -> None:
    client.cookies.set("__Host-snc_session", "nope", domain="snc.test")

    resp = await client.get("/api/me")

    assert resp.status_code == 401


async def test_validation_error_is_422_problem_with_field_errors(client: AsyncClient) -> None:
    resp = await client.post("/api/auth/otp/verify", json={"email": "a@b.co", "code": "12"})

    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == "validation_failed"
    assert {"loc": ["body", "code"], "msg": body["errors"][0]["msg"]} in body["errors"]


async def test_unknown_body_field_is_rejected(client: AsyncClient) -> None:
    resp = await client.post("/api/auth/otp/request", json={"email": "a@b.co", "extra": 1})

    assert resp.status_code == 422


async def test_unknown_route_is_404_problem(client: AsyncClient) -> None:
    resp = await client.get("/api/nope")

    assert resp.status_code == 404
    assert resp.json()["code"] == "not_found"


async def test_unimplemented_public_endpoint_is_501(client: AsyncClient) -> None:
    resp = await client.post("/api/auth/otp/request", json={"email": "a@b.co"})

    assert resp.status_code == 501
    assert resp.json()["code"] == "not_implemented"
