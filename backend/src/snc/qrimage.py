"""Static QR upload (SPEC §4 *Static QR*): sniff, bound, re-encode.

- Type by magic bytes only (PNG signature, JPEG SOI + marker); never by name or header.
- Dimensions from the header before any pixel is decoded (``Image.open`` is lazy), at most
  4096 x 4096, as a decompression-bomb guard; ``Image.MAX_IMAGE_PIXELS`` is set to the same bound so
  Pillow refuses anything larger even if a header lies.
- Re-encode PNG → PNG (alpha kept), JPEG → JPEG quality 90. Nothing from ``info``/EXIF is passed to
  ``save``, so metadata (GPS position, camera, comments) does not survive.

CPU-bound: callers run ``reencode`` in a worker thread.
"""

from __future__ import annotations

import io
from typing import Final, Literal

from PIL import Image, ImageOps

MAX_BYTES: Final = 1024 * 1024
MAX_SIDE: Final = 4096
Image.MAX_IMAGE_PIXELS = MAX_SIDE * MAX_SIDE

Mime = Literal["image/png", "image/jpeg"]
_PNG_SIG: Final = b"\x89PNG\r\n\x1a\n"
_JPEG_SOI: Final = b"\xff\xd8\xff"


class UnsupportedImageError(ValueError):
    """Not a PNG or JPEG by its bytes (→ 415)."""


class InvalidImageError(ValueError):
    """Right type, but corrupt or too large in pixels (→ 422)."""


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
            upright = ImageOps.exif_transpose(im)
            out = io.BytesIO()
            if mime == "image/png":
                upright.save(out, format="PNG", optimize=True)
            else:
                rgb = upright if upright.mode in {"RGB", "L"} else upright.convert("RGB")
                rgb.save(out, format="JPEG", quality=90)
    except (UnsupportedImageError, InvalidImageError):
        raise
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        # Pillow reports truncated/corrupt files as OSError or SyntaxError.
        raise InvalidImageError("image could not be decoded") from exc
    if out.tell() > MAX_BYTES:
        raise InvalidImageError("re-encoded image exceeds 1 MiB")
    return out.getvalue(), mime
