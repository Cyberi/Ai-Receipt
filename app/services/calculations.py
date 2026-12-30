"""Parsing drafts into typed invoices and checking the arithmetic.

Rules (all covered by tests):

* Money is ``Decimal``. Rounding is ``ROUND_HALF_UP`` to a whole currency unit.
* A difference of at most ``TOLERANCE`` (one currency unit) is treated as
  rounding noise and is *not* reported. Anything larger is a real mismatch.
* Extracted values are never modified to make a warning disappear. The server
  only reports the expected value next to the value printed on the document.
* ``None`` means unknown. It is never silently treated as ``0`` — with one
  explicit exception: a discount or prepayment that is absent from the document
  counts as ``0`` *for the check only*, and that assumption is reported.
"""

from __future__ import annotations

from decimal import Decimal

from app.schemas import (
    ComputedTotals,
    Invoice,
    InvoiceDraft,
    Issue,
    Item,
    ValidationReport,
)
from app.utils.numbers import (
    InvalidNumberError,
    dec_str,
    format_amount,
    parse_decimal,
    round_money,
)

TOLERANCE = Decimal(1)
_ZERO = Decimal(0)

_NUMERIC_LABELS = {
    "quantity": "تعداد",
    "unit_price": "قیمت واحد",
    "line_total": "جمع ردیف",
    "items_sum": "جمع اقلام",
    "discount": "تخفیف",
    "tax_rate": "نرخ مالیات",
    "tax": "مالیات",
    "prepayment": "پیش‌پرداخت",
    "payable": "مبلغ قابل پرداخت",
}


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    return text or None


def build_invoice(draft: InvoiceDraft) -> tuple[Invoice, list[Issue]]:
    """Convert a draft into a typed invoice.

    Unreadable numbers become ``None`` in the typed invoice and are reported as
    ``value.invalid`` issues, so callers can refuse to export them.
    """
    issues: list[Issue] = []

    def num(raw: str | None, field: str, *, item_id: str | None = None, percent: bool = False):
        try:
            return parse_decimal(raw, allow_percent=percent)
        except InvalidNumberError:
            label = _NUMERIC_LABELS[field.rsplit(".", 1)[-1]]
            issues.append(
                Issue(
                    code="value.invalid",
                    severity="error",
                    message=f"«{raw}» در فیلد «{label}» عدد معتبری نیست.",
                    field=field,
                    item_id=item_id,
                    actual=raw,
                )
            )
            return None

    items: list[Item] = []
    seen: set[str] = set()
    for index, row in enumerate(draft.items, start=1):
        item_id = row.id.strip() or f"r{index}"
        while item_id in seen:
            item_id = f"{item_id}_"
        seen.add(item_id)
        prefix = f"items.{item_id}"
        items.append(
            Item(
                id=item_id,
                code=_clean_text(row.code),
                description=_clean_text(row.description),
                quantity=num(row.quantity, f"{prefix}.quantity", item_id=item_id),
                unit=_clean_text(row.unit),
                unit_price=num(row.unit_price, f"{prefix}.unit_price", item_id=item_id),
                line_total=num(row.line_total, f"{prefix}.line_total", item_id=item_id),
                uncertain=row.uncertain,
            )
        )

    invoice = Invoice(
        invoice_number=_clean_text(draft.invoice_number),
        date=_clean_text(draft.date),
        vendor=_clean_text(draft.vendor),
        buyer=_clean_text(draft.buyer),
        currency=draft.currency,
        items=items,
        items_sum=num(draft.items_sum, "items_sum"),
        discount=num(draft.discount, "discount"),
        tax_rate=num(draft.tax_rate, "tax_rate", percent=True),
        tax=num(draft.tax, "tax"),
        prepayment=num(draft.prepayment, "prepayment"),
        payable=num(draft.payable, "payable"),
    )
    return invoice, issues


def _differs(expected: Decimal, actual: Decimal, tolerance: Decimal) -> bool:
    return abs(expected - actual) > tolerance


def validate_invoice(draft: InvoiceDraft, *, tolerance: Decimal = TOLERANCE) -> ValidationReport:
    """Run every arithmetic and completeness check and return a report."""
    invoice, issues = build_invoice(draft)
    invalid_fields = {i.field for i in issues if i.code == "value.invalid"}

    rows_sum = _ZERO
    rows_sum_complete = True

    for item in invoice.items:
        prefix = f"items.{item.id}"
        if item.uncertain:
            issues.append(
                Issue(
                    code="row.uncertain",
                    severity="warning",
                    message="این ردیف نامطمئن علامت خورده است؛ با تصویر سند مقایسه کنید.",
                    field=prefix,
                    item_id=item.id,
                )
            )
        if not item.description:
            issues.append(
                Issue(
                    code="row.empty_description",
                    severity="warning",
                    message="شرح این ردیف خالی است.",
                    field=f"{prefix}.description",
                    item_id=item.id,
                )
            )
        if item.line_total is None:
            rows_sum_complete = False
            if f"{prefix}.line_total" not in invalid_fields:
                issues.append(
                    Issue(
                        code="row.missing_total",
                        severity="warning",
                        message="جمع این ردیف خوانده نشده است.",
                        field=f"{prefix}.line_total",
                        item_id=item.id,
                    )
                )
        else:
            rows_sum += item.line_total

        if any(v is not None and v < 0 for v in (item.quantity, item.unit_price, item.line_total)):
            issues.append(
                Issue(
                    code="row.negative",
                    severity="warning",
                    message="در این ردیف مقدار منفی وجود دارد؛ درستی آن را بررسی کنید.",
                    field=prefix,
                    item_id=item.id,
                )
            )

        if None not in (item.quantity, item.unit_price, item.line_total):
            expected = item.quantity * item.unit_price  # type: ignore[operator]
            if _differs(expected, item.line_total, tolerance):  # type: ignore[arg-type]
                issues.append(
                    Issue(
                        code="row.mismatch",
                        severity="error",
                        message=(
                            f"تعداد × قیمت واحد برابر {format_amount(round_money(expected))} "
                            f"می‌شود، نه {format_amount(item.line_total)}."
                        ),
                        field=f"{prefix}.line_total",
                        item_id=item.id,
                        expected=dec_str(round_money(expected)),
                        actual=dec_str(item.line_total),
                    )
                )

    computed = ComputedTotals(
        rows_sum=dec_str(rows_sum) if invoice.items else None,
        rows_sum_complete=rows_sum_complete,
    )

    # --- sum of rows vs declared sum -----------------------------------
    if (
        invoice.items_sum is not None
        and invoice.items
        and rows_sum_complete
        and _differs(rows_sum, invoice.items_sum, tolerance)
    ):
        issues.append(
            Issue(
                code="sum.mismatch",
                severity="error",
                message=(
                    f"جمع اقلام روی سند ({format_amount(invoice.items_sum)}) با جمع ردیف‌ها "
                    f"({format_amount(rows_sum)}) برابر نیست."
                ),
                field="items_sum",
                expected=dec_str(rows_sum),
                actual=dec_str(invoice.items_sum),
            )
        )

    # --- base for tax / payable ------------------------------------------
    base: Decimal | None = invoice.items_sum
    if base is None and invoice.items and rows_sum_complete:
        base = rows_sum
    computed.base = dec_str(base)

    discount = invoice.discount if invoice.discount is not None else _ZERO
    prepayment = invoice.prepayment if invoice.prepayment is not None else _ZERO
    taxable = base - discount if base is not None else None

    # --- tax ----------------------------------------------------------------
    if invoice.tax_rate is not None and not (_ZERO <= invoice.tax_rate <= 100):
        issues.append(
            Issue(
                code="tax_rate.range",
                severity="warning",
                message="نرخ مالیات باید بین ۰ و ۱۰۰ باشد.",
                field="tax_rate",
                actual=dec_str(invoice.tax_rate),
            )
        )
    elif invoice.tax_rate is not None and taxable is not None:
        expected_tax = round_money(taxable * invoice.tax_rate / 100)
        computed.expected_tax = dec_str(expected_tax)
        if invoice.tax is not None and _differs(expected_tax, invoice.tax, tolerance):
            issues.append(
                Issue(
                    code="tax.mismatch",
                    severity="error",
                    message=(
                        f"مالیات روی سند ({format_amount(invoice.tax)}) با نرخ "
                        f"{dec_str(invoice.tax_rate)}٪ از {format_amount(taxable)} "
                        f"برابر {format_amount(expected_tax)} نمی‌شود."
                    ),
                    field="tax",
                    expected=dec_str(expected_tax),
                    actual=dec_str(invoice.tax),
                )
            )

    # --- payable -------------------------------------------------------------
    if taxable is not None and invoice.tax is not None:
        expected_payable = taxable + invoice.tax - prepayment
        computed.expected_payable = dec_str(expected_payable)
        if invoice.discount is None:
            computed.assumed_zero.append("discount")
        if invoice.prepayment is None:
            computed.assumed_zero.append("prepayment")
        if invoice.payable is not None and _differs(expected_payable, invoice.payable, tolerance):
            issues.append(
                Issue(
                    code="payable.mismatch",
                    severity="error",
                    message=(
                        f"مبلغ قابل پرداخت روی سند ({format_amount(invoice.payable)}) با "
                        "جمع − تخفیف + مالیات − پیش‌پرداخت "
                        f"({format_amount(expected_payable)}) برابر نیست."
                    ),
                    field="payable",
                    expected=dec_str(expected_payable),
                    actual=dec_str(invoice.payable),
                )
            )
    elif invoice.payable is not None and invoice.items:
        issues.append(
            Issue(
                code="payable.unverified",
                severity="info",
                message=(
                    "برای بررسی مبلغ قابل پرداخت، مقدار مالیات لازم است؛ "
                    "اگر سند مالیات ندارد ۰ وارد کنید."
                ),
                field="tax",
            )
        )

    if computed.assumed_zero:
        names = " و ".join(_NUMERIC_LABELS[n] for n in computed.assumed_zero)
        issues.append(
            Issue(
                code="assumption.zero",
                severity="info",
                message=f"{names} روی سند نیامده؛ در بررسی ۰ در نظر گرفته شد.",
            )
        )

    if invoice.currency is None:
        issues.append(
            Issue(
                code="currency.missing",
                severity="info",
                message="واحد پول مشخص نیست؛ برای خروجی مودیان آن را انتخاب کنید.",
                field="currency",
            )
        )

    open_count = sum(1 for i in issues if i.severity in ("error", "warning"))
    return ValidationReport(issues=issues, computed=computed, open_count=open_count)
