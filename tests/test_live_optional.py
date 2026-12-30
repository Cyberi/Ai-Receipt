"""Optional integration test against the real OpenRouter API.

Skipped by default (it spends credits). Run it deliberately with:

    RUN_LIVE_OPENROUTER=1 OPENROUTER_API_KEY=... pytest tests/test_live_optional.py
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.config import Settings
from app.services.extraction import extract_invoice
from app.services.openrouter import OpenRouterClient
from app.utils.images import prepare_image

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not os.environ.get("RUN_LIVE_OPENROUTER"), reason="live API test is opt-in"),
]

SAMPLE = Path(__file__).resolve().parents[1] / "tools" / "sample_invoice.png"


async def test_real_model_reads_the_sample_invoice():
    settings = Settings(_env_file=None, openrouter_api_key=os.environ["OPENROUTER_API_KEY"])
    image = prepare_image(
        SAMPLE.read_bytes(), max_bytes=8_000_000, max_pixels=40_000_000, min_side=300
    )
    draft = await extract_invoice(OpenRouterClient(settings), image, max_items=50)
    assert len(draft.items) >= 4
