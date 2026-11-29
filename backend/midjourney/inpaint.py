"""Client for MJ's Vary Region editor backend (the embedded app behind `MJ::Inpaint` buttons).

Pressing the button yields an INTERACTION_IFRAME_MODAL_CREATE whose custom_id is
`MJ::iframe::<code>`; the code alone authorises these calls (the official editor sends no
other credentials). The mask is a black/white image at the size of the editor's image:
white = regenerate, black = keep.
"""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass
from urllib.parse import urljoin

import httpx
from PIL import Image, ImageOps

from .rest import USER_AGENT

BASE = "https://936929561302675456.discordsays.com/.proxy/inpaint/"


class InpaintError(RuntimeError):
    pass


@dataclass(frozen=True)
class ImageInfo:
    image_url: str
    prompt: str


def build_mask(mask: bytes, size: tuple[int, int]) -> str:
    """Scale a user mask to MJ's image size, force pure black/white, return base64 WebP."""
    img = Image.open(io.BytesIO(mask))
    if img.mode in ("RGBA", "LA") or "transparency" in img.info:
        # transparent = keep; paint opaque pixels white
        alpha = img.convert("RGBA").getchannel("A")
        gray = Image.composite(img.convert("L"), Image.new("L", img.size, 0), alpha)
    else:
        gray = img.convert("L")
    gray = gray.resize(size, Image.Resampling.NEAREST).point(lambda v: 255 if v > 128 else 0)
    out = io.BytesIO()
    gray.convert("RGB").save(out, "WEBP", lossless=True)
    return base64.b64encode(out.getvalue()).decode()


def mask_coverage(mask: bytes) -> float:
    """Share of the image that will be regenerated (0..1)."""
    gray = ImageOps.grayscale(Image.open(io.BytesIO(mask)).convert("RGB"))
    hist = gray.point(lambda v: 255 if v > 128 else 0).histogram()
    return hist[255] / max(1, sum(hist))


class InpaintClient:
    def __init__(self, http: httpx.AsyncClient | None = None):
        self._http = http or httpx.AsyncClient(timeout=60, headers={"User-Agent": USER_AGENT})

    async def image_info(self, code: str) -> ImageInfo:
        response = await self._http.get(urljoin(BASE, f"api/get-image-info/{code}"))
        data = _json(response)
        if response.status_code != 200 or "image_url" not in data:
            raise InpaintError(data.get("message") or data.get("error") or f"HTTP {response.status_code}")
        return ImageInfo(urljoin(BASE, data["image_url"]), data.get("prompt", ""))

    async def image_size(self, url: str) -> tuple[int, int]:
        response = await self._http.get(url)
        response.raise_for_status()
        return Image.open(io.BytesIO(response.content)).size

    async def submit(self, code: str, mask_b64: str, prompt: str) -> dict:
        response = await self._http.post(
            urljoin(BASE, f"api/submit-job/{code}"),
            json={"mask": mask_b64, "prompt": prompt},
            headers={"Accept": "application/json"},
        )
        data = _json(response)
        if response.status_code != 200:
            raise InpaintError(data.get("message") or f"HTTP {response.status_code}")
        return data


def _json(response: httpx.Response) -> dict:
    try:
        data = response.json()
    except ValueError:
        return {"message": response.text[:300]}
    return data if isinstance(data, dict) else {}
