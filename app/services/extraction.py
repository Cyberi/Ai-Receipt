"""Turn a prepared image into an :class:`InvoiceDraft` using the vision model.

The model output is treated as untrusted text: it is parsed tolerantly,
coerced field by field, and anything unreadable is kept as raw text so the
user sees it and the validator flags it — nothing is invented or dropped
silently.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.errors import ExtractionError
from app.schemas import Currency, InvoiceDraft, ItemDraft
from app.services.openrouter import OpenRouterClient
from app.utils.images import PreparedImage
from app.utils.numbers import InvalidNumberError, dec_str, normalize_digits, parse_decimal

logger = logging.getLogger(__name__)

_FENCE = "`" * 3

PROMPT = (
    "این تصویر یک فاکتور / رسید / پیش‌فاکتور فروش فارسی است. فقط یک JSON خام "
    f"(بدون {_FENCE} و بدون متن اضافه) با این ساختار برگردان:\n"
    '{"invoice_number": string|null, "date": string|null, "vendor": string|null, '
    '"buyer": string|null, "currency": string|null, "items": [{"code": string|null, '
    '"description": string, "quantity": number|null, "unit": string|null, '
    '"unit_price": number|null, "line_total": number|null, "uncertain": boolean}], '
    '"items_sum": number|null, "discount": number|null, "tax_rate": number|null, '
    '"tax": number|null, "prepayment": number|null, "payable": number|null}\n'
    "نگاشت ستون‌های جدول اقلام (نام ستون در سند ممکن است متفاوت باشد):\n"
    "- شرح / نام / کالا / شرح کالا / شرح خدمات → description\n"
    "- فی / فی واحد / قیمت واحد / مبلغ واحد / Rate / Unit Price → unit_price (قیمت هر یک واحد)\n"
    "- تعداد / مقدار / متراژ / Qty / Count → quantity\n"
    "- واحد → unit\n"
    "- قیمت کل / مبلغ کل / جمع کلِ ردیف / Amount / Total → line_total (باید برابر فی × تعداد باشد)\n"
    "نگاشت بخش جمع‌ها:\n"
    "- جمع کل / جمع / جمع اقلام / جمع جزء → items_sum\n"
    "- تخفیف → discount\n"
    "- نرخ مالیات / درصد مالیات → tax_rate (عدد بدون علامت درصد)\n"
    "- مالیات / مالیات ارزش / مالیات و عوارض → tax\n"
    "- پیش‌پرداخت / پیش پرداخت / بیعانه → prepayment\n"
    "- قابل پرداخت / مبلغ قابل پرداخت / جمع قابل پرداخت → payable\n"
    "قوانین:\n"
    "1) items فقط ردیف‌های جدول اصلی اقلام است. شرح شامل نام کالا به‌همراه مارک/مدل اگر در سند هست؛ "
    "code برابر کد/مدل کالا اگر ستون جدا دارد.\n"
    "2) اگر ستون تعداد شامل واحد است (مثل ۱ عدد، ۲ کلاف، ۲ پرس)، فقط عدد را در quantity و واحد را در unit بگذار.\n"
    "3) اعداد را بدون هیچ جداکننده برگردان (بدون کاما/اسلش/فاصله) و با همه‌ی صفرها "
    "(مثلاً 1250000 نه 1,250,000).\n"
    "4) اقلامِ بخش خلاصه (تخفیف/مالیات/پیش‌پرداخت) را هرگز داخل items نگذار؛ اگر در سند نیستند null بگذار. "
    "مقدار نامشخص را 0 ننویس.\n"
    "5) currency را فقط اگر واحد پول صریحاً چاپ شده بود (ریال/تومان) برگردان؛ وگرنه null.\n"
    "6) هیچ ردیف یا عددی اختراع نکن؛ فقط آنچه روی تصویر است. اگر ناخواناست uncertain:true."
)

_NULL_WORDS = {"", "null", "none", "nan", "n/a", "-", "—", "–", "نامشخص"}
_KNOWN_KEYS = {
    "invoice_number", "date", "vendor", "buyer", "currency", "items",
    "items_sum", "discount", "tax_rate", "tax", "prepayment", "payable",
}  # fmt: skip


# --------------------------------------------------------------------------
# JSON extraction
# --------------------------------------------------------------------------
def extract_json_object(text: str) -> str | None:
    """Return the first balanced ``{...}`` block (string-aware), or ``None``."""
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    in_string = False
    escaped = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    return None


def parse_json_lenient(block: str) -> Any | None:
    """``json.loads`` with one repair attempt (trailing commas)."""
    try:
        return json.loads(block)
    except ValueError:
        pass
    try:
        return json.loads(re.sub(r",\s*([}\]])", r"\1", block))
    except ValueError:
        return None


# --------------------------------------------------------------------------
# Field coercion
# --------------------------------------------------------------------------
def _text(value: Any, *, digits: bool = False) -> str | None:
    if value is None or isinstance(value, (dict, list)):
        return None
    text = str(value).strip()
    if text.lower() in _NULL_WORDS:
        return None
    return normalize_digits(text) if digits else text


def _number(value: Any, *, percent: bool = False) -> str | None:
    """Normalised number text; unreadable values are kept verbatim for review."""
    if value is None or isinstance(value, (dict, list)):
        return None
    if isinstance(value, str) and value.strip().lower() in _NULL_WORDS:
        return None
    try:
        parsed = parse_decimal(value, allow_percent=percent)
    except InvalidNumberError:
        return str(value).strip()[:64]
    return dec_str(parsed)


def normalize_currency(value: Any) -> Currency | None:
    if not isinstance(value, str):
        return None
    text = value.strip().lower()
    if "ریال" in text or text in {"irr", "rial", "rials"}:
        return Currency.IRR
    if "تومان" in text or text in {"irt", "toman", "tomans"}:
        return Currency.IRT
    return None


def _truthy(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "بله"}
    return bool(value)


def draft_from_model_data(data: Any, *, max_items: int) -> InvoiceDraft:
    if isinstance(data, dict) and "items" not in data and len(data) == 1:
        only = next(iter(data.values()))
        if isinstance(only, dict):
            data = only
    if not isinstance(data, dict) or not (_KNOWN_KEYS & data.keys()):
        raise ExtractionError(
            "bad_model_output",
            "پاسخ مدل قابل خواندن نبود.",
            hint="دوباره تلاش کنید یا تصویر واضح‌تری بفرستید.",
            retryable=True,
        )

    raw_items = data.get("items")
    items: list[ItemDraft] = []
    if isinstance(raw_items, list):
        for raw in raw_items[:max_items]:
            if not isinstance(raw, dict):
                continue
            items.append(
                ItemDraft(
                    id=f"r{len(items) + 1}",
                    code=_text(raw.get("code"), digits=True),
                    description=_text(raw.get("description")),
                    quantity=_number(raw.get("quantity")),
                    unit=_text(raw.get("unit")),
                    unit_price=_number(raw.get("unit_price")),
                    line_total=_number(raw.get("line_total")),
                    uncertain=_truthy(raw.get("uncertain")),
                )
            )

    return InvoiceDraft(
        invoice_number=_text(data.get("invoice_number"), digits=True),
        date=_text(data.get("date"), digits=True),
        vendor=_text(data.get("vendor")),
        buyer=_text(data.get("buyer")),
        currency=normalize_currency(data.get("currency")),
        items=items,
        items_sum=_number(data.get("items_sum")),
        discount=_number(data.get("discount")),
        tax_rate=_number(data.get("tax_rate"), percent=True),
        tax=_number(data.get("tax")),
        prepayment=_number(data.get("prepayment")),
        payable=_number(data.get("payable")),
    )


def _is_empty(draft: InvoiceDraft) -> bool:
    scalars = (
        draft.invoice_number, draft.date, draft.vendor, draft.buyer, draft.items_sum,
        draft.discount, draft.tax_rate, draft.tax, draft.prepayment, draft.payable,
    )  # fmt: skip
    return not draft.items and all(v is None for v in scalars)


def parse_model_output(text: str, *, max_items: int) -> InvoiceDraft:
    block = extract_json_object(text)
    if block is None:
        raise ExtractionError(
            "bad_model_output",
            "پاسخ مدل قابل خواندن نبود.",
            hint="دوباره تلاش کنید یا تصویر واضح‌تری بفرستید.",
            retryable=True,
        )
    data = parse_json_lenient(block)
    if data is None:
        raise ExtractionError(
            "bad_model_output",
            "پاسخ مدل قابل خواندن نبود.",
            hint="دوباره تلاش کنید یا تصویر واضح‌تری بفرستید.",
            retryable=True,
        )
    draft = draft_from_model_data(data, max_items=max_items)
    if _is_empty(draft):
        raise ExtractionError(
            "nothing_found",
            "در این تصویر اطلاعات فاکتور پیدا نشد.",
            hint="تصویر واضح‌تری از کل سند انتخاب کنید.",
            status_code=422,
        )
    return draft


# --------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------
async def extract_invoice(
    client: OpenRouterClient,
    image: PreparedImage,
    *,
    max_items: int,
    max_attempts: int = 2,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> InvoiceDraft:
    """Ask the model to read ``image``; retry only on retryable failures."""
    last: ExtractionError | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            completion = await client.complete(prompt=PROMPT, image_data_url=image.data_url)
            return parse_model_output(completion.text, max_items=max_items)
        except ExtractionError as exc:
            last = exc
            if not exc.retryable or attempt == max_attempts:
                raise
            logger.info("Extraction attempt %s failed (%s); retrying", attempt, exc.code)
            if exc.code != "bad_model_output":
                await sleep(0.8 * attempt)
    assert last is not None  # pragma: no cover
    raise last  # pragma: no cover
