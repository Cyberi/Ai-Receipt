"""Image validation and preparation.

The file type is decided from the *content* (magic bytes + Pillow), never from
the filename or the client-supplied MIME type. Everything is done in memory.
"""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

from app.errors import ImageError

ACCEPTED_FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
ACCEPTED_LABELS = ["JPG", "PNG", "WebP"]
_JPEG_STEPS = (92, 85, 78, 70)
_SEND_LIMIT_BYTES = 4 * 1024 * 1024


@dataclass(frozen=True)
class PreparedImage:
    data: bytes
    media_type: str
    width: int
    height: int
    source_format: str

    @property
    def data_url(self) -> str:
        return f"data:{self.media_type};base64,{base64.b64encode(self.data).decode('ascii')}"


def _sniff(raw: bytes) -> str | None:
    if raw.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "WEBP"
    return None


def _not_image() -> ImageError:
    return ImageError(
        "invalid_image",
        "این فایل تصویر معتبری نیست.",
        hint="تصویر JPG، PNG یا WebP انتخاب کنید.",
    )


def _flatten(img: Image.Image) -> Image.Image:
    """Return an RGB image, compositing transparency onto white."""
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        canvas = Image.new("RGB", rgba.size, (255, 255, 255))
        canvas.paste(rgba, mask=rgba.getchannel("A"))
        return canvas
    return img.convert("RGB")


def prepare_image(
    raw: bytes,
    *,
    max_bytes: int,
    max_pixels: int,
    min_side: int,
    target_width: int = 2000,
    max_side: int = 4096,
) -> PreparedImage:
    """Validate ``raw`` and return a normalised JPEG ready to send to the model."""
    if not raw:
        raise ImageError("empty_file", "فایل خالی است.", hint="تصویر دیگری انتخاب کنید.")
    if len(raw) > max_bytes:
        raise ImageError(
            "file_too_large",
            f"حجم فایل از {max_bytes // (1024 * 1024)} مگابایت بیشتر است.",
            hint="تصویر را فشرده یا با ابعاد کمتر ذخیره کنید.",
            status_code=413,
        )
    sniffed = _sniff(raw)
    if sniffed is None:
        raise _not_image()

    try:
        probe = Image.open(io.BytesIO(raw))
        fmt = probe.format
        width, height = probe.size
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise _not_image() from exc
    if fmt not in ACCEPTED_FORMATS or fmt != sniffed:
        raise _not_image()
    if width * height > max_pixels:
        raise ImageError(
            "image_too_large",
            "ابعاد تصویر بیش از حد بزرگ است.",
            hint="تصویر را با ابعاد کمتر ذخیره کنید.",
        )
    if min(width, height) < min_side:
        raise ImageError(
            "image_too_small",
            f"تصویر برای خواندن خیلی کوچک است؛ هر ضلع دست‌کم {min_side} پیکسل لازم است.",
            hint="تصویر واضح‌تر یا با کیفیت بالاتر انتخاب کنید.",
        )

    try:
        probe.verify()
        img = Image.open(io.BytesIO(raw))
        img.load()
        img = ImageOps.exif_transpose(img)
        img = _flatten(img)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ImageError(
            "corrupt_image",
            "فایل تصویر خراب است و خوانده نشد.",
            hint="تصویر را دوباره ذخیره کنید یا از سند عکس تازه بگیرید.",
        ) from exc

    img = _fit(img, target_width=target_width, max_side=max_side)
    data = _encode(img)
    return PreparedImage(data, "image/jpeg", img.width, img.height, fmt)


def _fit(img: Image.Image, *, target_width: int, max_side: int) -> Image.Image:
    """Upscale narrow scans up to 3x (never past ``max_side``) and shrink huge ones."""
    w, h = img.size
    scale = min(target_width / w, 3.0) if w < target_width else target_width / w
    longest = max(w, h) * scale
    if longest > max_side:
        scale *= max_side / longest
    if abs(scale - 1) < 0.02:
        return img
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    return img.resize(size, Image.Resampling.LANCZOS)


def _encode(img: Image.Image) -> bytes:
    current = img
    for _ in range(3):
        for quality in _JPEG_STEPS:
            buf = io.BytesIO()
            current.save(buf, format="JPEG", quality=quality, optimize=True)
            if buf.tell() <= _SEND_LIMIT_BYTES:
                return buf.getvalue()
        current = current.resize(
            (max(1, int(current.width * 0.8)), max(1, int(current.height * 0.8))),
            Image.Resampling.LANCZOS,
        )
    return buf.getvalue()  # pragma: no cover - extremely unlikely
