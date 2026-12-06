"""QR test images built with zxing-cpp's encoder (the same library the server decodes with)."""

from __future__ import annotations

import io
from collections.abc import Callable
from typing import cast

import zxingcpp
from PIL import Image

# Shaped like a personal VietQR (EMVCo); the checksum is not real, the server doesn't check it.
TEXT = (
    "00020101021138570010A0000007270127000697043601130011001234567"
    "02080QRIBFTTA53037045802VN6304C1D2"
)
# The stub leaves create_barcode's **kwargs untyped; we never pass any, so pin the signature.
_create = cast(
    "Callable[[str, zxingcpp.BarcodeFormat], zxingcpp.Barcode]",
    zxingcpp.create_barcode,  # pyright: ignore[reportUnknownMemberType]
)


def qr(text: str = TEXT, *, scale: int = 8) -> Image.Image:
    """Mode "L", black on white, with the standard 4-module quiet zone on every side."""
    view = memoryview(_create(text, zxingcpp.BarcodeFormat.QRCode).to_image(scale=scale))
    assert view.shape is not None
    height, width = view.shape
    return Image.frombytes("L", (width, height), view.tobytes())


def modules(text: str = TEXT) -> int:
    """Modules per side of the symbol (without quiet zone)."""
    return qr(text, scale=1).width - 8


def screenshot(
    code: Image.Image, *, at: tuple[int, int] = (250, 700), angle: float = 0
) -> Image.Image:
    """A tall banking-app-like screen with a coloured header and the code pasted off-centre."""
    shot = Image.new("RGB", (1080, 2200), (240, 245, 250))
    shot.paste((0, 90, 60), (0, 0, 1080, 300))
    tilted = code.convert("RGB").rotate(angle, expand=True, fillcolor=(240, 245, 250))
    shot.paste(tilted, at)
    return shot


def encode(im: Image.Image, fmt: str = "PNG", **save: object) -> bytes:
    out = io.BytesIO()
    im.save(out, format=fmt, **save)
    return out.getvalue()


def read(data: bytes) -> list[zxingcpp.Barcode]:
    with Image.open(io.BytesIO(data)) as im:
        return [b for b in zxingcpp.read_barcodes(im.convert("L")) if b.valid]
