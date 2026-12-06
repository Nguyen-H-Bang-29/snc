"""SPEC v0.17 §4 Static QR: find the QR, straighten and crop it (pure, no DB)."""

from __future__ import annotations

import io

import pytest
from PIL import Image, ImageOps

from snc import qrimage
from tests import qr


def _out(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(qrimage.reencode(data)[0]))


def test_screenshot_is_cut_down_to_the_upright_code_with_a_quiet_zone() -> None:
    shot = qr.screenshot(qr.qr(), angle=7)

    out = _out(qr.encode(shot))
    (code,) = qr.read(qr.encode(out))

    assert code.text == qr.TEXT
    assert out.width == out.height < 600  # from 1080 x 2200
    assert abs(code.rotation) <= 1  # upright
    p = code.position
    module = (p.top_right.x - p.top_left.x) / qr.modules()
    assert min(p.top_left.x, p.top_left.y) >= 4 * module - 2
    assert out.width - max(p.bottom_right.x, p.bottom_right.y) >= 4 * module - 2
    assert out.getpixel((1, 1)) == (240, 245, 250)  # the margin is the screen's own background


def test_tilted_photo_is_straightened() -> None:
    code = qr.qr().convert("RGB")
    w, h = code.size
    # Perspective: the top edge narrower than the bottom, as when a phone leans back.
    photo = code.transform(
        (w + 120, h + 60),
        Image.Transform.QUAD,
        data=(-40, -20, -60, h + 30, w + 60, h + 30, w + 40, -20),
        fillcolor=(230, 230, 230),
    )

    (read,) = qr.read(qr.encode(_out(qr.encode(photo))))

    assert read.text == qr.TEXT
    p = read.position
    assert abs(p.top_right.y - p.top_left.y) <= 3
    assert abs(p.bottom_left.x - p.top_left.x) <= 3


def test_the_largest_of_several_codes_is_kept() -> None:
    shot = qr.screenshot(qr.qr("small one", scale=4), at=(40, 400))
    shot.paste(qr.qr(scale=10).convert("RGB"), (200, 900))

    assert [c.text for c in qr.read(qr.encode(_out(qr.encode(shot))))] == [qr.TEXT]


def test_code_on_transparent_background_is_flattened_onto_white() -> None:
    ink = qr.qr()
    rgba = Image.new("RGBA", ink.size, (0, 0, 0, 0))
    rgba.putalpha(ImageOps.invert(ink))  # black modules opaque, the rest transparent

    data, mime = qrimage.reencode(qr.encode(rgba))

    assert mime == "image/png"
    assert [c.text for c in qr.read(data)] == [qr.TEXT]


def test_jpeg_stays_jpeg_without_its_exif() -> None:
    exif = Image.Exif()
    exif[0x010F] = "SecretCam"
    exif[0x0112] = 6  # Orientation: rotate 90° CW to display
    jpeg = qr.encode(qr.screenshot(qr.qr()), "JPEG", exif=exif)

    data, mime = qrimage.reencode(jpeg)

    assert mime == "image/jpeg"
    assert b"SecretCam" not in data
    assert Image.open(io.BytesIO(data)).getexif().get(0x0112) is None
    assert [c.text for c in qr.read(data)] == [qr.TEXT]


@pytest.mark.parametrize(
    "image",
    [
        Image.new("RGB", (180, 180), (20, 83, 45)),  # like the app icon uploaded by mistake
        Image.new("L", (1, 1), 255),
    ],
    ids=["icon", "one-pixel"],
)
def test_no_code_is_refused(image: Image.Image) -> None:
    with pytest.raises(qrimage.QrNotFoundError):
        qrimage.reencode(qr.encode(image))


def test_unreadable_crop_falls_back_to_the_whole_image(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []
    real = qrimage._decode  # pyright: ignore[reportPrivateUsage]  # wrap, not replace

    def first_only(im: Image.Image) -> list[object]:
        calls.append(1)
        return list(real(im)) if len(calls) == 1 else []

    monkeypatch.setattr(qrimage, "_decode", first_only)
    shot = qr.screenshot(qr.qr())

    assert qrimage.crop_qr(shot) is shot
