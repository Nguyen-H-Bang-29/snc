"""Media storage (SPEC v0.16 §4): store, purge, sweep, settings, dev mount, real S3 (MinIO)."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import obstore
import pytest
from obstore.store import S3Store
from pydantic import ValidationError
from testcontainers.core.container import DockerContainer
from testcontainers.core.wait_strategies import LogMessageWaitStrategy

from snc import admin, media
from snc.main import create_app
from tests.conftest import make_settings
from tests.fakes import RecordingPurger

PNG = b"\x89PNG\r\n\x1a\n-not-really"
DB = "postgresql+psycopg://u:p@127.0.0.1:1/x"  # never connected: these apps skip lifespan


def test_new_keys_are_random_and_well_formed() -> None:
    keys = {media.new_key("image/png") for _ in range(100)} | {media.new_key("image/jpeg")}
    assert len(keys) == 101
    assert all(media.KEY_RE.match(k) for k in keys)


async def test_put_list_remove_purges_urls() -> None:
    purger = RecordingPurger()
    store = media.memory_media(purger=purger)
    keys = [media.new_key("image/png") for _ in range(3)]
    for k in keys:
        await store.put(k, PNG, "image/png")

    listed = {k async for k, _ in store.listing()}
    await store.remove(keys[:2])

    assert listed == set(keys)
    assert {k async for k, _ in store.listing()} == {keys[2]}
    assert purger.purged == [f"https://img.test/{k}" for k in keys[:2]]


async def test_discard_retries_then_logs_and_never_raises(
    caplog: pytest.LogCaptureFixture,
) -> None:
    calls: list[int] = []

    class Broken:
        async def purge(self, urls: object) -> None:
            calls.append(1)
            raise httpx.ConnectError("edge down")

    store = media.memory_media(purger=Broken())
    await store.discard([media.new_key("image/png")])
    assert len(calls) == 3
    assert "could not delete/purge" in caplog.text


async def test_discard_recovers_from_one_failed_purge() -> None:
    calls: list[int] = []

    class Flaky:
        async def purge(self, urls: object) -> None:
            calls.append(1)
            if len(calls) == 1:
                raise httpx.ConnectError("blip")

    store = media.memory_media(purger=Flaky())
    await store.discard([media.new_key("image/png")])
    assert len(calls) == 2


def test_local_backend_is_the_default_only_in_debug() -> None:
    assert make_settings(DB, media_backend=None, debug=True).media_backend == "local"
    inferred = make_settings(
        DB,
        media_backend=None,
        media_bucket="b",
        media_s3_endpoint="https://e",
        media_s3_key_id="k",
        media_s3_secret="s",
        media_public_url="https://img.test",
    )
    assert inferred.media_backend == "s3"


def test_purge_token_is_not_in_repr() -> None:
    assert "sekrit" not in repr(media.CloudflarePurger("z", "sekrit"))


async def test_cloudflare_purger_batches_by_30_with_its_token() -> None:
    calls: list[tuple[str, str, list[str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(
            (
                str(request.url),
                request.headers["authorization"],
                json.loads(request.content)["files"],
            )
        )
        return httpx.Response(200, json={"success": True})

    purger = media.CloudflarePurger("zone1", "tok", transport=httpx.MockTransport(handler))
    await purger.purge([f"https://img.test/{i}" for i in range(31)])

    assert [len(files) for _, _, files in calls] == [30, 1]
    assert calls[0][0] == "https://api.cloudflare.com/client/v4/zones/zone1/purge_cache"
    assert calls[0][1] == "Bearer tok"


async def test_cloudflare_purger_raises_on_refusal() -> None:
    purger = media.CloudflarePurger(
        "z", "t", transport=httpx.MockTransport(lambda _r: httpx.Response(403))
    )
    with pytest.raises(httpx.HTTPStatusError):
        await purger.purge(["https://img.test/x"])


async def test_sweep_deletes_only_old_unreferenced_objects() -> None:
    store = media.memory_media()
    kept, orphan = media.new_key("image/png"), media.new_key("image/jpeg")
    await store.put(kept, PNG, "image/png")
    await store.put(orphan, PNG, "image/jpeg")
    now = datetime.now(UTC)

    fresh = await admin.sweep(store, {kept}, now=now, dry_run=False)
    dry = await admin.sweep(store, {kept}, now=now + timedelta(hours=2), dry_run=True)
    swept = await admin.sweep(store, {kept}, now=now + timedelta(hours=2), dry_run=False)

    assert (fresh, dry, swept) == ([], [orphan], [orphan])  # grace period protects new uploads
    assert {k async for k, _ in store.listing()} == {kept}


# ---------------------------------------------------------------- settings
@pytest.mark.parametrize(
    "overrides",
    [
        {"media_backend": "s3"},
        {"media_bucket": "b"},
        {"media_bucket": "b", "media_s3_endpoint": "https://e", "media_s3_key_id": "k",
         "media_s3_secret": "s"},  # no public URL
        {"media_backend": "local", "media_bucket": "b"},  # stray S3 setting with local
        {"media_public_url": "img.snc.sarl"},  # not absolute
        {"media_backend": None, "debug": False},  # no bucket, no debug: must be explicit
        {"cf_zone_id": "z"},
        {"cf_purge_token": "t"},
    ],
)  # fmt: skip
def test_incomplete_media_settings_fail_at_startup(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        make_settings(DB, **overrides)


def test_s3_settings_build_an_s3_store_with_cloudflare_purge() -> None:
    cfg = make_settings(
        DB,
        media_backend="s3",
        media_bucket="snc-media",
        media_s3_endpoint="https://acct.r2.cloudflarestorage.com",
        media_s3_key_id="k",
        media_s3_secret="s",
        media_public_url="https://img.snc.sarl/",
        cf_zone_id="z",
        cf_purge_token="t",
    )
    store = media.build_media(cfg)
    assert isinstance(store.store, S3Store)
    assert isinstance(store.purger, media.CloudflarePurger)
    assert store.url("pay-qr/x.png") == "https://img.snc.sarl/pay-qr/x.png"


# ---------------------------------------------------------------- dev mount
async def test_dev_store_is_served_same_origin_with_edge_headers(tmp_path: Path) -> None:
    app = create_app(make_settings(DB, media_dir=tmp_path, public_base_url="https://snc.test"))
    store: media.MediaStore = app.state.media
    key = media.new_key("image/png")
    await store.put(key, PNG, "image/png")
    url = store.url(key)
    assert url == f"https://snc.test/media/{key}"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://snc.test"
    ) as c:
        got = await c.get(f"/media/{key}")
        missing = await c.get("/media/pay-qr/nope.png")

    assert (got.status_code, got.content) == (200, PNG)
    assert got.headers["content-type"] == "image/png"
    assert got.headers["x-content-type-options"] == "nosniff"
    assert got.headers["cache-control"] == media.CACHE_CONTROL
    assert missing.status_code == 404


# ---------------------------------------------------------------- real S3 (SeaweedFS)
# MinIO no longer publishes images on Docker Hub; SeaweedFS's S3 gateway speaks the same API.
SEAWEED = "chrislusf/seaweedfs:4.56"


@pytest.fixture(scope="module")
def s3() -> Iterator[S3Store]:
    container = (
        DockerContainer(SEAWEED)
        .with_exposed_ports(8333)
        .with_command("server -s3 -dir=/data")
        .waiting_for(LogMessageWaitStrategy("Start Seaweed S3 API Server").with_startup_timeout(90))
    )
    with container:
        base = f"http://{container.get_container_host_ip()}:{container.get_exposed_port(8333)}"
        # No identities configured → anonymous access; obstore can't create buckets, so do it here.
        for _ in range(50):
            try:
                if httpx.put(f"{base}/snc-media", timeout=5).status_code in {200, 409}:
                    break
            except httpx.TransportError:
                pass
            time.sleep(0.2)
        yield S3Store(
            "snc-media",
            endpoint=base,
            access_key_id="test",
            secret_access_key="test",
            region="us-east-1",
            client_options={"allow_http": True},
        )


@pytest.mark.db  # needs Docker
async def test_s3_objects_carry_type_and_immutable_cache_control(s3: S3Store) -> None:
    store = media.MediaStore(s3, "https://img.test", RecordingPurger())
    key = media.new_key("image/png")
    await store.put(key, PNG, "image/png")

    got = await obstore.get_async(s3, key)
    assert bytes(await got.bytes_async()) == PNG
    assert got.attributes.get("Content-Type") == "image/png"
    assert got.attributes.get("Cache-Control") == media.CACHE_CONTROL
    assert key in {k async for k, _ in store.listing()}

    await store.remove([key])
    await store.remove([key])  # idempotent on S3
    assert key not in {k async for k, _ in store.listing()}
