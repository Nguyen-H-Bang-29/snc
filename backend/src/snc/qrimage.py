"""Static QR upload (SPEC §4 *Static QR*): sniff, bound, re-encode.

- Type by magic bytes only (PNG signature, JPEG SOI + marker); never by name or header.
- Dimensions from the header before any pixel is decoded (``Image.open`` is lazy), at most
  4096 x 4096, as a decompression-bomb guard; ``Image.MAX_IMAGE_PIXELS`` is set to the same bound so
  Pillow refuses anything larger even if a header lies.
- Re-encode PNG → PNG, JPEG → JPEG quality 90. Nothing from ``info``/EXIF is passed to ``save``, so
  metadata (GPS position, camera, comments) does not survive.
- SPEC v0.17: the image must contain a readable QR code (ISO/IEC 18004), decoded with zxing-cpp.
  Only the largest code is kept: its four corners, pushed out by a quiet zone, are warped to an
  upright square (``Image.transform(QUAD)``, a bilinear quad→square map: exact for rotation,
  close enough for the mild perspective of a phone photo), flattened onto white. If the crop no
  longer decodes to the same bytes, the whole (upright) image is kept.

CPU-bound: callers run ``reencode`` in a worker thread.
"""

from __future__ import annotations

import io
from typing import Final, Literal

import zxingcpp
from PIL import Image, ImageOps

MAX_BYTES: Final = 1024 * 1024
MAX_SIDE: Final = 4096
Image.MAX_IMAGE_PIXELS = MAX_SIDE * MAX_SIDE

Mime = Literal["image/png", "image/jpeg"]
_PNG_SIG: Final = b"\x89PNG\r\n\x1a\n"
_JPEG_SOI: Final = b"\xff\xd8\xff"
# Quiet zone as a fraction of the symbol's side: 4 modules of the smallest QR (version 1, 21
# modules), so at least 4 modules for every version (ISO/IEC 18004 quiet zone = 4 modules).
_QUIET: Final = 4 / 21
_QR: Final = zxingcpp.BarcodeFormats(zxingcpp.BarcodeFormat.QRCode)


class UnsupportedImageError(ValueError):
    """Not a PNG or JPEG by its bytes (→ 415)."""


class InvalidImageError(ValueError):
    """Right type, but corrupt or too large in pixels (→ 422 validation_failed)."""


class QrNotFoundError(ValueError):
    """A valid image without a readable QR code (→ 422 qr_not_found)."""


def sniff(data: bytes) -> Mime:
    if data.startswith(_PNG_SIG):
        return "image/png"
    if data.startswith(_JPEG_SOI):
        return "image/jpeg"
    raise UnsupportedImageError("not a PNG or JPEG")


def reencode(data: bytes) -> tuple[bytes, Mime]:
    mime = sniff(data)
    try:
        with Image.open(io.BytesIO(data)) as im:
            # MPO = JPEG with extra frames (many phone cameras); the first frame is the photo.
            if im.format not in ({"PNG"} if mime == "image/png" else {"JPEG", "MPO"}):
                raise UnsupportedImageError("content does not match its signature")
            width, height = im.size
            if width > MAX_SIDE or height > MAX_SIDE:
                raise InvalidImageError(f"image is {width}x{height}; at most {MAX_SIDE}x{MAX_SIDE}")
            im.load()
            # Metadata is dropped, so apply the EXIF rotation to the pixels first.
            upright = crop_qr(ImageOps.exif_transpose(im))
            out = io.BytesIO()
            if mime == "image/png":
                upright.save(out, format="PNG", optimize=True)
            else:
                rgb = upright if upright.mode in {"RGB", "L"} else upright.convert("RGB")
                rgb.save(out, format="JPEG", quality=90)
    except (UnsupportedImageError, InvalidImageError, QrNotFoundError):
        raise
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        # Pillow reports truncated/corrupt files as OSError or SyntaxError.
        raise InvalidImageError("image could not be decoded") from exc
    if out.tell() > MAX_BYTES:
        raise InvalidImageError("re-encoded image exceeds 1 MiB")
    return out.getvalue(), mime


def crop_qr(im: Image.Image) -> Image.Image:
    """The largest QR code in ``im``, upright and square with a white quiet zone; ``im`` itself if
    that crop would not decode. Raises ``QrNotFoundError`` when there is no readable code."""
    flat = _flatten(im)
    codes = _decode(flat)
    if not codes:
        raise QrNotFoundError("no readable QR code in the image")
    best = max(codes, key=lambda b: _area(_corners(b)))
    quad = _expand(_corners(best), 1 + 2 * _QUIET)
    side = min(MAX_SIDE, max(1, round(max(_dist(quad[i], quad[(i + 1) % 4]) for i in range(4)))))
    ul, ur, lr, ll = quad
    cropped = flat.transform(
        (side, side),
        Image.Transform.QUAD,
        data=(
            *ul,
            *ll,
            *lr,
            *ur,
        ),  # Pillow's order: upper-left, lower-left, lower-right, upper-right
        resample=Image.Resampling.BICUBIC,
        fillcolor=255 if flat.mode == "L" else (255, 255, 255),
    )
    if any(c.bytes == best.bytes for c in _decode(cropped)):
        return cropped
    return im


Point = tuple[float, float]


def _flatten(im: Image.Image) -> Image.Image:
    """Mode L or RGB; transparency composited onto white (a QR drawn on transparent is common)."""
    if im.mode in {"L", "RGB"}:
        return im
    rgba = im.convert("RGBA")
    white = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
    white.alpha_composite(rgba)
    return white.convert("RGB")


def _decode(im: Image.Image) -> list[zxingcpp.Barcode]:
    return [b for b in zxingcpp.read_barcodes(im.convert("L"), formats=_QR) if b.valid]


def _corners(code: zxingcpp.Barcode) -> tuple[Point, Point, Point, Point]:
    """Upper-left, upper-right, lower-right, lower-left in the symbol's own orientation."""
    p = code.position
    ul, ur, lr, ll = (
        (float(q.x), float(q.y)) for q in (p.top_left, p.top_right, p.bottom_right, p.bottom_left)
    )
    return ul, ur, lr, ll


def _area(quad: tuple[Point, ...]) -> float:
    """Shoelace formula."""
    n = len(quad)
    return (
        abs(
            sum(
                quad[i][0] * quad[(i + 1) % n][1] - quad[(i + 1) % n][0] * quad[i][1]
                for i in range(n)
            )
        )
        / 2
    )


def _expand(
    quad: tuple[Point, Point, Point, Point], factor: float
) -> tuple[Point, Point, Point, Point]:
    cx = sum(x for x, _ in quad) / 4
    cy = sum(y for _, y in quad) / 4
    a, b, c, d = ((cx + (x - cx) * factor, cy + (y - cy) * factor) for x, y in quad)
    return a, b, c, d


def _dist(p: Point, q: Point) -> float:
    return ((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2) ** 0.5
