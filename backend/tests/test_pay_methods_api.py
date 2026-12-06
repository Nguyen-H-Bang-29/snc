"""Receiving money (SPEC §3 A7, §4 *Static QR*, payment-method invariant)."""

from __future__ import annotations

import io

import pytest
from httpx import AsyncClient
from PIL import Image, PngImagePlugin
from sqlalchemy.ext.asyncio import AsyncSession

from snc.models import Bill, BillShare, User
from snc.settings import SESSION_COOKIE
from tests.factories import make_session, make_user

pytestmark = pytest.mark.db

VCB = "970436"
JSON_CT = {"content-type": "application/json"}


def _png(size: tuple[int, int] = (8, 8), *, text: str | None = None) -> bytes:
    info = PngImagePlugin.PngInfo()
    if text:
        info.add_text("Comment", text)
    out = io.BytesIO()
    Image.new("RGBA", size, (20, 83, 45, 128)).save(out, format="PNG", pnginfo=info)
    return out.getvalue()


def _jpeg_with_exif() -> bytes:
    exif = Image.Exif()
    exif[0x010F] = "SecretCam"  # Make
    out = io.BytesIO()
    Image.new("RGB", (8, 8), (200, 10, 10)).save(out, format="JPEG", exif=exif)
    return out.getvalue()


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
    await api.put("/api/me/pay-qr", content=_png(), headers={"content-type": "image/png"})
    assert (await api.patch("/api/me", json={"bank": None})).status_code == 200


# ---------------------------------------------------------------- static QR
async def test_png_upload_is_reencoded_and_served_with_nosniff(
    api: AsyncClient, db: AsyncSession
) -> None:
    me = await _me(api, db)
    resp = await api.put(
        "/api/me/pay-qr", content=_png(text="secret"), headers={"content-type": "image/png"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["has_pay_qr"] is True

    got = await api.get(f"/api/users/{me.id}/pay-qr")

    assert got.headers["content-type"] == "image/png"
    assert got.headers["x-content-type-options"] == "nosniff"
    assert b"secret" not in got.content
    with Image.open(io.BytesIO(got.content)) as im:
        assert (im.format, im.mode, im.size) == ("PNG", "RGBA", (8, 8))


async def test_type_comes_from_the_bytes_and_exif_is_dropped(
    api: AsyncClient, db: AsyncSession
) -> None:
    me = await _me(api, db)
    jpeg = _jpeg_with_exif()
    assert b"SecretCam" in jpeg
    resp = await api.put("/api/me/pay-qr", content=jpeg, headers={"content-type": "image/png"})
    assert resp.status_code == 200, resp.text

    got = await api.get(f"/api/users/{me.id}/pay-qr")

    assert got.headers["content-type"] == "image/jpeg"
    assert b"SecretCam" not in got.content


async def test_exif_rotation_is_applied_before_it_is_dropped(
    api: AsyncClient, db: AsyncSession
) -> None:
    me = await _me(api, db)
    exif = Image.Exif()
    exif[0x0112] = 6  # Orientation: rotate 90° CW to display
    out = io.BytesIO()
    Image.new("RGB", (16, 8), (0, 0, 0)).save(out, format="JPEG", exif=exif)
    await api.put("/api/me/pay-qr", content=out.getvalue(), headers={"content-type": "image/jpeg"})

    got = await api.get(f"/api/users/{me.id}/pay-qr")

    with Image.open(io.BytesIO(got.content)) as im:
        assert im.size == (8, 16)
        assert im.getexif().get(0x0112) is None


async def test_not_an_image_is_415(api: AsyncClient, db: AsyncSession) -> None:
    await _me(api, db)
    resp = await api.put(
        "/api/me/pay-qr", content=b"GIF89a....", headers={"content-type": "image/png"}
    )
    assert (resp.status_code, resp.json()["code"]) == (415, "unsupported_media_type")


async def test_corrupt_png_is_422(api: AsyncClient, db: AsyncSession) -> None:
    await _me(api, db)
    resp = await api.put(
        "/api/me/pay-qr", content=_png()[:40], headers={"content-type": "image/png"}
    )
    assert (resp.status_code, resp.json()["code"]) == (422, "validation_failed")


async def test_too_many_pixels_is_422_before_decoding(api: AsyncClient, db: AsyncSession) -> None:
    await _me(api, db)
    resp = await api.put(
        "/api/me/pay-qr", content=_png((4097, 1)), headers={"content-type": "image/png"}
    )
    assert resp.status_code == 422
    assert "4096" in resp.json()["detail"]


async def test_over_one_mib_is_413(api: AsyncClient, db: AsyncSession) -> None:
    await _me(api, db)
    resp = await api.put(
        "/api/me/pay-qr",
        content=b"\x89PNG\r\n\x1a\n" + b"\0" * (1024 * 1024),
        headers={"content-type": "image/png"},
    )
    assert (resp.status_code, resp.json()["code"]) == (413, "payload_too_large")


async def test_delete_qr_respects_the_invariant_and_is_idempotent(
    api: AsyncClient, db: AsyncSession
) -> None:
    me = await _me(api, db)
    await api.put("/api/me/pay-qr", content=_png(), headers={"content-type": "image/png"})
    await _open_bill(db, me)

    blocked = await api.delete("/api/me/pay-qr", headers=JSON_CT)
    assert (blocked.status_code, blocked.json()["code"]) == (409, "payment_method_in_use")

    await api.patch("/api/me", json={"bank": _bank()})
    assert (await api.delete("/api/me/pay-qr", headers=JSON_CT)).status_code == 204
    assert (await api.delete("/api/me/pay-qr", headers=JSON_CT)).status_code == 204
    assert (await api.get(f"/api/users/{me.id}/pay-qr")).status_code == 404


async def test_banks_list(api: AsyncClient, db: AsyncSession) -> None:
    await _me(api, db)
    resp = await api.get("/api/banks")
    assert resp.status_code == 200
    vcb = next(b for b in resp.json() if b["bin"] == VCB)
    assert (vcb["code"], vcb["short_name"]) == ("VCB", "Vietcombank")
    assert "max-age" in resp.headers["cache-control"]
