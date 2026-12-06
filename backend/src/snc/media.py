"""Media storage for static QR images (SPEC v0.16 §4 *Media storage*).

Objects live in an S3-compatible bucket (production: Cloudflare R2 behind ``https://img.snc.sarl``);
in dev, a local directory the API serves under ``/media/``. Keys are capability names: 128 random
bits, a new one per upload, nothing about the owner. Objects are immutable, so the edge and the
browser may cache them for a year; a replaced or deleted object is deleted and its URL purged from
Cloudflare's cache after the user row commits (``discard``, run as a background task).

Built on obstore (Development Seed; Rust ``object_store`` underneath), which gives S3, local and
in-memory stores behind one async API.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import secrets
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Final, Literal, Protocol

import httpx
import obstore
from fastapi import Depends, Request
from obstore.store import LocalStore, MemoryStore, ObjectStore, S3Store

from snc.settings import Settings

if TYPE_CHECKING:  # stub-only types; used for a local variable annotation, never evaluated
    from obstore._list import (  # pyright: ignore[reportMissingModuleSource]  # .pyi only
        ListStream,
        ObjectMeta,
    )

log = logging.getLogger(__name__)

PREFIX: Final = "pay-qr/"
KEY_RE: Final = re.compile(r"^pay-qr/[0-9a-f]{32}\.(png|jpg)$")
CACHE_CONTROL: Final = "public, max-age=31536000, immutable"
_EXT: Final = {"image/png": "png", "image/jpeg": "jpg"}
_PURGE_BATCH: Final = 30  # Cloudflare: at most 30 URLs per purge call on the Free plan


def new_key(mime: Literal["image/png", "image/jpeg"]) -> str:
    return f"{PREFIX}{secrets.token_hex(16)}.{_EXT[mime]}"


class Purger(Protocol):
    async def purge(self, urls: Sequence[str]) -> None: ...


class NoPurge:
    """Dev and tests: nothing caches the local store."""

    async def purge(self, urls: Sequence[str]) -> None:
        return None


@dataclass(frozen=True, slots=True)
class CloudflarePurger:
    """Purge by URL (all plans). The token may only purge this zone's cache."""

    zone_id: str
    token: str = field(repr=False)
    timeout: float = 10.0
    transport: httpx.AsyncBaseTransport | None = None  # tests

    async def purge(self, urls: Sequence[str]) -> None:
        endpoint = f"https://api.cloudflare.com/client/v4/zones/{self.zone_id}/purge_cache"
        headers = {"Authorization": f"Bearer {self.token}"}
        async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
            for i in range(0, len(urls), _PURGE_BATCH):
                resp = await client.post(
                    endpoint, json={"files": list(urls[i : i + _PURGE_BATCH])}, headers=headers
                )
                resp.raise_for_status()


@dataclass(frozen=True, slots=True)
class MediaStore:
    store: ObjectStore
    public_base: str  # no trailing slash
    purger: Purger
    # LocalStore can't store attributes (obstore raises); the dev static mount sets the headers.
    with_attributes: bool = True
    retry_delay: float = 1.0  # seconds; doubles per attempt

    def url(self, key: str | None) -> str | None:
        return None if key is None else f"{self.public_base}/{key}"

    async def put(self, key: str, data: bytes, mime: str) -> None:
        if self.with_attributes:
            attributes = {"Content-Type": mime, "Cache-Control": CACHE_CONTROL}
            await obstore.put_async(self.store, key, data, attributes=attributes)
        else:
            await obstore.put_async(self.store, key, data)

    async def remove(self, keys: Sequence[str]) -> None:
        """Delete, then purge the edge. Raises on failure (the sweep reports it)."""
        if not keys:
            return
        for key in keys:
            with contextlib.suppress(FileNotFoundError):  # LocalStore; S3 deletes are idempotent
                await obstore.delete_async(self.store, key)
        await self.purger.purge([u for k in keys if (u := self.url(k)) is not None])

    async def discard(self, keys: Sequence[str], *, attempts: int = 3) -> None:
        """Background-task form of ``remove``: never raises. Retried with backoff because a
        missed purge can't be repaired later: the sweep only sees objects still in the bucket, and
        the edge may keep an immutable copy for up to a year."""
        for attempt in range(1, attempts + 1):
            try:
                await self.remove(keys)
            except Exception:  # logged after the last attempt; nothing else can recover it
                if attempt == attempts:
                    log.exception("media: could not delete/purge %d object(s)", len(keys))
                    return
                await asyncio.sleep(self.retry_delay * 2 ** (attempt - 1))
            else:
                return

    async def listing(self) -> AsyncIterator[tuple[str, datetime]]:
        # The overload set mentions arro3 (Arrow) types, which aren't installed, so pyright sees
        # Unknown in it; the return_arrow=False overload we call is fully typed.
        stream: ListStream[Sequence[ObjectMeta]] = obstore.list(  # pyright: ignore[reportUnknownMemberType]
            self.store, prefix=PREFIX, chunk_size=500, return_arrow=False
        )
        async for batch in stream:
            for meta in batch:
                yield meta["path"], meta["last_modified"]


def build_media(settings: Settings) -> MediaStore:
    """Pure (no network): bad configuration fails at startup."""
    purger: Purger = (
        CloudflarePurger(settings.cf_zone_id, settings.cf_purge_token.get_secret_value())
        if settings.cf_zone_id
        else NoPurge()
    )
    if settings.media_backend == "s3":
        store = S3Store(
            settings.media_bucket,
            endpoint=settings.media_s3_endpoint,
            access_key_id=settings.media_s3_key_id,
            secret_access_key=settings.media_s3_secret.get_secret_value(),
            region="auto",  # R2
        )
        return MediaStore(store, settings.media_public_url.rstrip("/"), purger)
    directory = local_media_dir(settings)
    directory.mkdir(parents=True, exist_ok=True)
    base = settings.media_public_url or f"{settings.public_base_url}/media"
    return MediaStore(LocalStore(directory), base.rstrip("/"), purger, with_attributes=False)


def local_media_dir(settings: Settings) -> Path:
    return settings.media_dir.resolve()


def memory_media(public_base: str = "https://img.test", purger: Purger | None = None) -> MediaStore:
    """Tests."""
    return MediaStore(MemoryStore(), public_base, purger or NoPurge(), retry_delay=0)


def get_media(request: Request) -> MediaStore:
    """Tests replace ``app.state.media`` (see tests/conftest.py)."""
    media: MediaStore = request.app.state.media
    return media


Media = Annotated[MediaStore, Depends(get_media)]
