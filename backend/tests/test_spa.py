"""SPA hosting from the API process (SPEC v0.11 §7)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from snc.main import create_app
from snc.spa import SpaFiles
from tests.conftest import make_settings

pytestmark = pytest.mark.db


@pytest.fixture
def build(tmp_path: Path) -> Path:
    (tmp_path / "200.html").write_text("<!doctype html><title>shell</title>")
    (tmp_path / "favicon.png").write_bytes(b"\x89PNG")
    asset = tmp_path / "_app" / "immutable" / "entry"
    asset.mkdir(parents=True)
    (asset / "app.abc123.js").write_text("console.log(1)")
    return tmp_path


@pytest.fixture
async def spa(database_url: str, build: Path) -> AsyncIterator[AsyncClient]:
    app = create_app(make_settings(database_url, spa_dir=str(build)))
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="https://snc.test") as c,
    ):
        yield c


async def test_hashed_assets_are_immutable(spa: AsyncClient) -> None:
    resp = await spa.get("/_app/immutable/entry/app.abc123.js")
    assert resp.status_code == 200
    assert resp.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert resp.headers["x-content-type-options"] == "nosniff"


async def test_other_files_revalidate(spa: AsyncClient) -> None:
    resp = await spa.get("/favicon.png")
    assert (resp.status_code, resp.headers["cache-control"]) == (200, "no-cache")


@pytest.mark.parametrize("path", ["/", "/events/123", "/i/some-token"])
async def test_client_routes_get_the_shell(spa: AsyncClient, path: str) -> None:
    resp = await spa.get(path)
    assert resp.status_code == 200
    assert "shell" in resp.text
    assert resp.headers["cache-control"] == "no-cache"


async def test_api_still_wins_and_unknown_api_is_problem_json(spa: AsyncClient) -> None:
    assert (await spa.get("/api/me")).status_code == 401
    missing = await spa.get("/api/nope")
    assert missing.status_code == 404
    assert missing.headers["content-type"] == "application/problem+json"


async def test_missing_assets_under_immutable_fall_back_without_immutable_caching(
    spa: AsyncClient,
) -> None:
    resp = await spa.get("/_app/immutable/gone.js")
    assert resp.headers["cache-control"] == "no-cache"


def test_build_without_fallback_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=r"200\.html"):
        SpaFiles(tmp_path, "/api")
