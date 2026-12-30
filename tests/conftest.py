from __future__ import annotations

import io
import json
from collections.abc import Callable

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.config import Settings
from app.main import create_app

FAKE_KEY = "test-key-not-a-real-secret-0000"
MODEL_JSON = {
    "invoice_number": "۱۲۳۴", "date": "۱۴۰۳/۰۷/۲۱", "vendor": "فروشگاه آریا", "buyer": "شرکت نمونه", "currency": "تومان",
    "items": [
        {"code": "A1", "description": "کابل شبکه", "quantity": 2, "unit": "عدد", "unit_price": 1000, "line_total": 2000, "uncertain": False},
        {"code": None, "description": "سوکت", "quantity": 3, "unit": "عدد", "unit_price": 500, "line_total": 1400, "uncertain": True},
    ],
    "items_sum": 3400, "discount": None, "tax_rate": 10, "tax": 340, "prepayment": None, "payable": 3740,
}

def make_settings(**overrides) -> Settings:
    base = {"openrouter_api_key": FAKE_KEY, "_env_file": None}; base.update(overrides); return Settings(**base)

def completion_response(payload: dict | str, finish: str = "stop") -> httpx.Response:
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": finish}]})

def png_bytes(size=(900, 1200), color="white", text="فاکتور") -> bytes:
    img = Image.new("RGB", size, color); ImageDraw.Draw(img).text((40, 40), text, fill="black"); buf = io.BytesIO(); img.save(buf, format="PNG"); return buf.getvalue()

def jpeg_bytes(size=(900, 1200)) -> bytes:
    buf = io.BytesIO(); Image.new("RGB", size, "white").save(buf, format="JPEG"); return buf.getvalue()

@pytest.fixture
def make_client() -> Callable[..., TestClient]:
    def build(handler=None, **settings_overrides) -> TestClient:
        handler = handler or (lambda request: completion_response(MODEL_JSON))
        return TestClient(create_app(make_settings(**settings_overrides), openrouter_transport=httpx.MockTransport(handler)))
    return build

@pytest.fixture
def client(make_client) -> TestClient:
    return make_client()
