"""CSV / TSV exports built from the *final, edited* invoice.

Security: any text cell that a spreadsheet could read as a formula is
neutralised (OWASP "CSV injection"). Numeric cells are written from parsed
``Decimal`` values, so they can never carry a formula.

Currency: the "Moadian helper" CSV is always in rial. Toman amounts are
multiplied by 10 exactly once, here. If the currency is unknown nothing is
converted and the export is refused.
"""

from __future__ import annotations

import csv
import io
import re
from decimal import Decimal

from app.errors import ExportError
from app.schemas import Currency, Invoice
from app.utils.numbers import dec_str, normalize_digits, round_money

UTF8_BOM = "\ufeff"
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\uff1d", "\uff0b", "\uff0d", "\uff20")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_BIDI_CONTROL_RE = re.compile(r"[\u202a-\u202e\u2066-\u2069]")

ITEMS_HEADER = [
    "شماره", "تاریخ", "فروشنده", "خریدار", "واحد پول", "ردیف",
    "کد کالا", "شرح", "تعداد", "واحد", "قیمت واحد", "جمع ردیف",
]  # fmt: skip

TSV_HEADER = ["ردیف", "کد", "شرح", "تعداد", "واحد", "قیمت واحد", "جمع ردیف"]

MOADIAN_HEADER = [
    "شماره صورتحساب", "تاریخ", "نام فروشنده", "نام خریدار", "ردیف", "کد کالا", "شرح",
    "مقدار", "واحد", "مبلغ واحد (ریال)", "مبلغ کل (ریال)", "تخفیف (ریال)",
    "نرخ مالیات %", "مالیات (ریال)", "پیش‌پرداخت (ریال)", "مبلغ قابل پرداخت (ریال)",
]  # fmt: skip


def safe_text(value: str | None) -> str:
    """Return ``value`` with control characters removed and formulas defused."""
    if not value:
        return ""
    text = _BIDI_CONTROL_RE.sub("", _CONTROL_RE.sub("", value))
    probe = text.lstrip(" \t\r\n")
    if probe.startswith(_FORMULA_PREFIXES) or text.startswith(("\t", "\r")):
        return "'" + text
    return text


def _plain(value: str | None) -> str:
    """Single-line text for TSV (tabs and line breaks would break the grid)."""
    return safe_text(value).replace("\t", " ").replace("\r", " ").replace("\n", " ")


def _num(value: Decimal | None) -> str:
    return dec_str(value) or ""


def _write(rows: list[list[str]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerows(rows)
    return (UTF8_BOM + buf.getvalue()).encode("utf-8")


def items_csv(invoice: Invoice) -> bytes:
    rows: list[list[str]] = [ITEMS_HEADER]
    currency = invoice.currency.label if invoice.currency else ""
    for index, item in enumerate(invoice.items, start=1):
        rows.append(
            [
                safe_text(invoice.invoice_number),
                safe_text(invoice.date),
                safe_text(invoice.vendor),
                safe_text(invoice.buyer),
                currency,
                str(index),
                safe_text(item.code),
                safe_text(item.description),
                _num(item.quantity),
                safe_text(item.unit),
                _num(item.unit_price),
                _num(item.line_total),
            ]
        )
    return _write(rows)


def tsv_text(invoice: Invoice) -> str:
    """Tab-separated table for pasting into Excel (no BOM, no quoting)."""
    lines = ["\t".join(TSV_HEADER)]
    for index, item in enumerate(invoice.items, start=1):
        cells = [
            str(index),
            _plain(item.code),
            _plain(item.description),
            _num(item.quantity),
            _plain(item.unit),
            _num(item.unit_price),
            _num(item.line_total),
        ]
        lines.append("\t".join(cells))
    return "\r\n".join(lines)


def rial_factor(currency: Currency | None) -> Decimal:
    if currency is None:
        raise ExportError(
            "currency_required",
            "واحد پول مشخص نیست.",
            hint="واحد پول را مشخص کنید تا تبدیل مبلغ انجام شود.",
            fields=["currency"],
        )
    return Decimal(10) if currency is Currency.IRT else Decimal(1)


def _rial(value: Decimal | None, factor: Decimal) -> str:
    if value is None:
        return ""
    return dec_str(round_money(value * factor)) or ""


def moadian_helper_csv(invoice: Invoice) -> bytes:
    """Helper CSV in rial. Invoice-level amounts appear on the first row only.

    This is *not* an officially validated Moadian import file; see
    ``docs/MOADIAN_CSV.md``.
    """
    factor = rial_factor(invoice.currency)
    rows: list[list[str]] = [MOADIAN_HEADER]
    for index, item in enumerate(invoice.items, start=1):
        first = index == 1
        rows.append(
            [
                safe_text(invoice.invoice_number),
                safe_text(invoice.date),
                safe_text(invoice.vendor),
                safe_text(invoice.buyer),
                str(index),
                safe_text(item.code),
                safe_text(item.description),
                _num(item.quantity),
                safe_text(item.unit),
                _rial(item.unit_price, factor),
                _rial(item.line_total, factor),
                _rial(invoice.discount, factor) if first else "",
                _num(invoice.tax_rate) if first else "",
                _rial(invoice.tax, factor) if first else "",
                _rial(invoice.prepayment, factor) if first else "",
                _rial(invoice.payable, factor) if first else "",
            ]
        )
    return _write(rows)


def export_basename(invoice: Invoice) -> str:
    """ASCII-only file name stem such as ``factor_1403-07-21``."""
    raw = normalize_digits(invoice.date or "")
    stem = re.sub(r"[^0-9A-Za-z]+", "-", raw).strip("-")[:20]
    return f"factor_{stem or 'undated'}"
