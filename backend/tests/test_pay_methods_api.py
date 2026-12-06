"""Receiving money (SPEC §3 A7, §4 *Static QR*, payment-method invariant)."""

from __future__ import annotations

import io

import obstore
import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from PIL import Image, PngImagePlugin
from sqlalchemy.ext.asyncio import AsyncSession

from snc import media
from snc.media import MediaStore
from snc.models import Bill, BillShare, User
from snc.settings import SESSION_COOKIE
from tests import qr
from tests.factories import make_session, make_user
from tests.fakes import RecordingPurger

pytestmark = pytest.mark.db

VCB = "970436"
JSON_CT = {"content-type": "application/json"}


def _png(size: tuple[int, int]) -> bytes:
    """A valid PNG without any QR code."""
    return qr.encode(Image.new("RGBA", size, (20, 83, 45, 128)))


def _qr_png(text: str = qr.TEXT, *, comment: str | None = None) -> bytes:
    info = PngImagePlugin.PngInfo()
    if comment:
        info.add_text("Comment", comment)
    return qr.encode(qr.qr(text).convert("RGBA"), pnginfo=info)


def _jpeg_with_exif() -> bytes:
    exif = Image.Exif()
    exif[0x010F] = "SecretCam"  # Make
    return qr.encode(qr.qr().convert("RGB"), "JPEG", exif=exif)


async def _me(api: AsyncClient, db: AsyncSession) -> User:
    user = await make_user(db, "u1")
    api.cookies.set(SESSION_COOKIE, await make_session(db, user), domain="snc.test")
    return user


async def _open_bill(db: AsyncSession, creditor: User) -> None:
    debtor = await make_user(db, "u9", creditor)
    bill = Bill(title="Cầu lông", creditor_id=creditor.id, total_vnd=100_000, split="equal")
    db.add(bill)
    await db.flush()
    db.add(BillShare(bill_id=bill.id, debtor_id=debtor.id, units=1, amount_vnd=100_000))
    await db.flush()


def _bank(**over: str) -> dict[str, str]:
    return {"bin": VCB, "account_no": "0011001234567", "account_name": "Nguyễn Thị Ánh Đào"} | over


# ---------------------------------------------------------------- bank account
async def test_bank_is_saved_with_the_name_as_banks_print_it(
    api: AsyncClient, db: AsyncSession
) -> None:
    await _me(api, db)
    resp = await api.patch("/api/me", json={"bank": _bank()})
    assert resp.status_code == 200, resp.text
    assert resp.json()["bank"] == _bank(account_name="NGUYEN THI ANH DAO")


@pytest.mark.parametrize(
    "bank",
    [_bank(bin="999999"), _bank(account_name="😀 !!"), _bank(account_no="12-34")],
    ids=["unknown-bin", "name-folds-to-nothing", "bad-account-no"],
)
async def test_bad_bank_is_422(api: AsyncClient, db: AsyncSession, bank: dict[str, str]) -> None:
    await _me(api, db)
    resp = await api.patch("/api/me", json={"bank": bank})
    assert (resp.status_code, resp.json()["code"]) == (422, "validation_failed")


async def test_removing_last_method_while_creditor_of_open_bill_is_409(
    api: AsyncClient, db: AsyncSession
) -> None:
    me = await _me(api, db)
    await api.patch("/api/me", json={"bank": _bank()})
    await _open_bill(db, me)

    resp = await api.patch("/api/me", json={"bank": None})

    assert (resp.status_code, resp.json()["code"]) == (409, "payment_method_in_use")


async def test_removing_bank_is_fine_with_a_qr_or_no_open_bill(
    api: AsyncClient, db: AsyncSession
) -> None:
    me = await _me(api, db)
    await api.patch("/api/me", json={"bank": _bank()})
    assert (await api.patch("/api/me", json={"bank": None})).json()["bank"] is None

    await api.patch("/api/me", json={"bank": _bank()})
    await _open_bill(db, me)
    await _put(api, _qr_png())
    assert (await api.patch("/api/me", json={"bank": None})).status_code == 200


# ---------------------------------------------------------------- static QR
async def _put(api: AsyncClient, body: bytes, ct: str = "image/png") -> Response:
    return await api.put("/api/me/pay-qr", content=body, headers={"content-type": ct})


def _media(app: FastAPI) -> MediaStore:
    store: MediaStore = app.state.media
    return store


async def _stored(app: FastAPI, url: str) -> bytes:
    store = _media(app)
    key = url.removeprefix(store.public_base + "/")
    return bytes(await (await obstore.get_async(store.store, key)).bytes_async())


async def _exists(app: FastAPI, url: str) -> bool:
    try:
        await _stored(app, url)
    except FileNotFoundError:
        return False
    return True


async def test_png_upload_is_reencoded_and_stored_under_a_random_key(
    api: AsyncClient, db: AsyncSession, app: FastAPI
) -> None:
    await _me(api, db)
    resp = await _put(api, _qr_png(comment="secret"))
    assert resp.status_code == 200, resp.text
    url: str = resp.json()["pay_qr_url"]

    assert url.startswith("https://img.test/")
    assert media.KEY_RE.match(url.removeprefix("https://img.test/"))
    assert url.endswith(".png")
    stored = await _stored(app, url)
    assert b"secret" not in stored
    with Image.open(io.BytesIO(stored)) as im:
        assert im.format == "PNG"
    assert [c.text for c in qr.read(stored)] == [qr.TEXT]
    assert (await api.get("/api/me")).json()["pay_qr_url"] == url


async def test_type_comes_from_the_bytes_and_exif_is_dropped(
    api: AsyncClient, db: AsyncSession, app: FastAPI
) -> None:
    await _me(api, db)
    jpeg = _jpeg_with_exif()
    assert b"SecretCam" in jpeg
    resp = await _put(api, jpeg, "image/png")
    assert resp.status_code == 200, resp.text

    url: str = resp.json()["pay_qr_url"]
    assert url.endswith(".jpg")
    assert b"SecretCam" not in await _stored(app, url)


async def test_image_without_a_qr_code_is_422_qr_not_found(
    api: AsyncClient, db: AsyncSession, app: FastAPI
) -> None:
    await _me(api, db)
    resp = await _put(api, _png((180, 180)))

    assert (resp.status_code, resp.json()["code"]) == (422, "qr_not_found")
    assert (await api.get("/api/me")).json()["pay_qr_url"] is None
    assert [k async for k, _ in _media(app).listing()] == []  # nothing written


async def test_screenshot_is_stored_as_the_cropped_code(
    api: AsyncClient, db: AsyncSession, app: FastAPI
) -> None:
    await _me(api, db)
    shot = qr.encode(qr.screenshot(qr.qr(), angle=5))
    url: str = (await _put(api, shot)).json()["pay_qr_url"]

    stored = await _stored(app, url)
    with Image.open(io.BytesIO(stored)) as im:
        assert im.width == im.height < 600
    assert [c.text for c in qr.read(stored)] == [qr.TEXT]


async def test_replacing_deletes_and_purges_the_old_object(
    api: AsyncClient, db: AsyncSession, app: FastAPI
) -> None:
    await _me(api, db)
    first: str = (await _put(api, _qr_png())).json()["pay_qr_url"]
    second: str = (await _put(api, _qr_png("another"))).json()["pay_qr_url"]

    assert first != second
    assert not await _exists(app, first)
    assert await _exists(app, second)
    purger = _media(app).purger
    assert isinstance(purger, RecordingPurger)
    assert purger.purged == [first]


async def test_storage_outage_is_503_and_keeps_the_old_image(
    api: AsyncClient, db: AsyncSession, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _me(api, db)
    old: str = (await _put(api, _qr_png())).json()["pay_qr_url"]

    async def boom(*_args: object, **_kwargs: object) -> None:
        raise OSError("bucket unreachable")

    monkeypatch.setattr(media.obstore, "put_async", boom)
    resp = await _put(api, _qr_png("another"))

    assert (resp.status_code, resp.json()["code"]) == (503, "service_unavailable")
    assert (await api.get("/api/me")).json()["pay_qr_url"] == old
    assert await _exists(app, old)


async def test_not_an_image_is_415(api: AsyncClient, db: AsyncSession) -> None:
    await _me(api, db)
    resp = await _put(api, b"GIF89a....")
    assert (resp.status_code, resp.json()["code"]) == (415, "unsupported_media_type")


async def test_corrupt_png_is_422(api: AsyncClient, db: AsyncSession) -> None:
    await _me(api, db)
    resp = await _put(api, _qr_png()[:40])
    assert (resp.status_code, resp.json()["code"]) == (422, "validation_failed")


async def test_too_many_pixels_is_422_before_decoding(api: AsyncClient, db: AsyncSession) -> None:
    await _me(api, db)
    resp = await _put(api, _png((4097, 1)))
    assert resp.status_code == 422
    assert "4096" in resp.json()["detail"]


async def test_over_one_mib_is_413(api: AsyncClient, db: AsyncSession) -> None:
    await _me(api, db)
    resp = await _put(api, b"\x89PNG\r\n\x1a\n" + b"\0" * (1024 * 1024))
    assert (resp.status_code, resp.json()["code"]) == (413, "payload_too_large")


async def test_delete_qr_respects_the_invariant_and_is_idempotent(
    api: AsyncClient, db: AsyncSession, app: FastAPI
) -> None:
    me = await _me(api, db)
    url: str = (await _put(api, _qr_png())).json()["pay_qr_url"]
    await _open_bill(db, me)

    blocked = await api.delete("/api/me/pay-qr", headers=JSON_CT)
    assert (blocked.status_code, blocked.json()["code"]) == (409, "payment_method_in_use")
    assert await _exists(app, url)

    await api.patch("/api/me", json={"bank": _bank()})
    assert (await api.delete("/api/me/pay-qr", headers=JSON_CT)).status_code == 204
    assert (await api.delete("/api/me/pay-qr", headers=JSON_CT)).status_code == 204
    assert (await api.get("/api/me")).json()["pay_qr_url"] is None
    assert not await _exists(app, url)


async def test_banks_list(api: AsyncClient, db: AsyncSession) -> None:
    await _me(api, db)
    resp = await api.get("/api/banks")
    assert resp.status_code == 200
    vcb = next(b for b in resp.json() if b["bin"] == VCB)
    assert (vcb["code"], vcb["short_name"]) == ("VCB", "Vietcombank")
    assert "max-age" in resp.headers["cache-control"]
