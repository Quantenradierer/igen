"""Image conversion: everything is stored as WebP (originals lossless, previews lossy)."""

from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image as PILImage

THUMB_SIZE = 512
PREVIEW_QUALITY = 80


@dataclass
class Processed:
    original: bytes
    thumbnail: bytes
    quadrants: list[bytes]
    width: int
    height: int


def _webp(img: PILImage.Image, lossless: bool = False, quality: int = PREVIEW_QUALITY) -> bytes:
    buf = io.BytesIO()
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
    if lossless:
        img.save(buf, "WEBP", lossless=True, method=4)
    else:
        img.save(buf, "WEBP", quality=quality, method=4)
    return buf.getvalue()


def _thumb(img: PILImage.Image, size: int = THUMB_SIZE) -> PILImage.Image:
    copy = img.copy()
    copy.thumbnail((size, size), PILImage.Resampling.LANCZOS)
    return copy


def process_result(data: bytes, is_grid: bool) -> Processed:
    img = PILImage.open(io.BytesIO(data))
    img.load()
    width, height = img.size
    quadrants = []
    if is_grid:
        hw, hh = width // 2, height // 2
        for x, y in ((0, 0), (hw, 0), (0, hh), (hw, hh)):
            quadrants.append(_webp(_thumb(img.crop((x, y, x + hw, y + hh)), 1024)))
    return Processed(_webp(img, lossless=True), _webp(_thumb(img)), quadrants, width, height)


def to_preview(data: bytes) -> bytes:
    img = PILImage.open(io.BytesIO(data))
    return _webp(_thumb(img), quality=70)


def normalize_upload(data: bytes, max_side: int = 2048) -> bytes:
    """Validate an uploaded/remote image and store it as WebP (q90, max 2048px)."""
    img = PILImage.open(io.BytesIO(data))
    img.load()
    if max(img.size) > max_side:
        img = _thumb(img, max_side)
    return _webp(img, quality=90)
