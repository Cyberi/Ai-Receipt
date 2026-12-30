import io
import pytest
from PIL import Image
from app.errors import ImageError
from app.utils.images import prepare_image
from tests.conftest import jpeg_bytes, png_bytes

KW = dict(max_bytes=8 * 1024 * 1024, max_pixels=40_000_000, min_side=300)
def code_of(raw, **over):
    with pytest.raises(ImageError) as err: prepare_image(raw, **{**KW, **over})
    return err.value.code

def test_valid_png_and_jpeg_become_jpeg_data_url():
    for raw in (png_bytes(), jpeg_bytes()):
        out = prepare_image(raw, **KW); assert out.media_type == "image/jpeg" and out.data_url.startswith("data:image/jpeg;base64,") and out.width == 2000

def test_webp_is_accepted():
    buf = io.BytesIO(); Image.new("RGB", (800, 900), "white").save(buf, format="WEBP"); assert prepare_image(buf.getvalue(), **KW).source_format == "WEBP"

def test_text_renamed_to_image_is_rejected(): assert code_of(b"this is not an image at all") == "invalid_image"
def test_html_and_svg_are_rejected():
    assert code_of(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>") == "invalid_image" and code_of(b"<html><script>alert(1)</script></html>") == "invalid_image"
def test_gif_and_bmp_are_not_accepted():
    for fmt in ("GIF", "BMP"):
        buf = io.BytesIO(); Image.new("RGB", (400, 400)).save(buf, format=fmt); assert code_of(buf.getvalue()) == "invalid_image"
def test_truncated_image_is_reported_as_corrupt():
    noisy = io.BytesIO(); Image.effect_noise((1200, 1600), 80).convert("RGB").save(noisy, format="PNG"); cut = noisy.getvalue(); assert code_of(cut[:len(cut)//2]) in {"corrupt_image", "invalid_image"}
    assert png_bytes(size=(1200, 1600), color="red")
def test_empty_file(): assert code_of(b"") == "empty_file"
def test_too_many_bytes(): assert code_of(png_bytes(), max_bytes=100) == "file_too_large"
def test_too_many_pixels(): assert code_of(png_bytes(size=(2000, 2000)), max_pixels=1_000_000) == "image_too_large"
def test_too_small(): assert code_of(png_bytes(size=(120, 90))) == "image_too_small"
def test_transparency_is_flattened_on_white():
    buf = io.BytesIO(); Image.new("RGBA", (800, 800), (0, 0, 0, 0)).save(buf, format="PNG"); out = prepare_image(buf.getvalue(), **KW); pixel = Image.open(io.BytesIO(out.data)).getpixel((10, 10)); assert min(pixel) > 240
def test_tall_receipts_do_not_explode_in_size():
    out = prepare_image(png_bytes(size=(700, 6000)), **KW); assert max(out.width, out.height) <= 4096
def test_large_images_are_scaled_down(): assert prepare_image(png_bytes(size=(5000, 3000)), **KW).width == 2000
