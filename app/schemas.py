"""Pydantic models.

Two layers on purpose:

* ``InvoiceDraft`` / ``ItemDraft`` — what travels over HTTP. Numbers are kept as
  *text* exactly as the user typed or the model returned them, so an unreadable
  value is never silently turned into ``0`` or ``None``.
* ``Invoice`` / ``Item`` — the clean, typed result of parsing a draft. Money is
  ``Decimal``; unknown values are ``None``.
"""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field


class Currency(StrEnum):
    IRR = "IRR"  # ریال
    IRT = "IRT"  # تومان

    @property
    def label(self) -> str:
        return "ریال" if self is Currency.IRR else "تومان"


def _to_text(value: object) -> str | None:
    """Accept JSON numbers or text for numeric fields and keep them as text."""
    if value is None:
        return None
    if isinstance(value, bool):
        return str(value)  # parsed later -> reported as invalid
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, (int, Decimal)):
        return str(value)
    if isinstance(value, str):
        return value
    return str(value)


def _max_len(limit: int):
    """Length cap that also accepts ``None`` (``Field(max_length=...)`` does not)."""

    def check(value: str | None) -> str | None:
        if value is not None and len(value) > limit:
            raise ValueError(f"must be at most {limit} characters")
        return value

    return AfterValidator(check)


NumText = Annotated[str | None, BeforeValidator(_to_text), _max_len(64)]
ShortText = Annotated[str | None, _max_len(300)]
LongText = Annotated[str | None, _max_len(1200)]
UnitText = Annotated[str | None, _max_len(60)]
NumberText = Annotated[str | None, _max_len(120)]
DateText = Annotated[str | None, _max_len(40)]


class ItemDraft(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: Annotated[str, _max_len(40)] = ""
    code: ShortText = None
    description: LongText = None
    quantity: NumText = None
    unit: UnitText = None
    unit_price: NumText = None
    line_total: NumText = None
    uncertain: bool = False


class InvoiceDraft(BaseModel):
    model_config = ConfigDict(extra="ignore")

    invoice_number: NumberText = None
    date: DateText = None
    vendor: ShortText = None
    buyer: ShortText = None
    currency: Currency | None = None
    items: list[ItemDraft] = Field(default_factory=list)
    items_sum: NumText = None
    discount: NumText = None
    tax_rate: NumText = None
    tax: NumText = None
    prepayment: NumText = None
    payable: NumText = None


# --------------------------------------------------------------------------
# Clean (typed) invoice
# --------------------------------------------------------------------------
class Item(BaseModel):
    id: str
    code: str | None = None
    description: str | None = None
    quantity: Decimal | None = None
    unit: str | None = None
    unit_price: Decimal | None = None
    line_total: Decimal | None = None
    uncertain: bool = False


class Invoice(BaseModel):
    invoice_number: str | None = None
    date: str | None = None
    vendor: str | None = None
    buyer: str | None = None
    currency: Currency | None = None
    items: list[Item] = Field(default_factory=list)
    items_sum: Decimal | None = None
    discount: Decimal | None = None
    tax_rate: Decimal | None = None
    tax: Decimal | None = None
    prepayment: Decimal | None = None
    payable: Decimal | None = None


# --------------------------------------------------------------------------
# Validation report
# --------------------------------------------------------------------------
Severity = Literal["error", "warning", "info"]


class Issue(BaseModel):
    code: str
    severity: Severity
    message: str
    field: str | None = None
    item_id: str | None = None
    expected: str | None = None
    actual: str | None = None


class ComputedTotals(BaseModel):
    """Values the server calculated, shown beside the values printed on the document."""

    rows_sum: str | None = None
    rows_sum_complete: bool = True
    base: str | None = None
    expected_tax: str | None = None
    expected_payable: str | None = None
    assumed_zero: list[str] = Field(default_factory=list)


class ValidationReport(BaseModel):
    issues: list[Issue] = Field(default_factory=list)
    computed: ComputedTotals = Field(default_factory=ComputedTotals)
    open_count: int = 0


# --------------------------------------------------------------------------
# API payloads
# --------------------------------------------------------------------------
class StatusResponse(BaseModel):
    configured: bool
    model: str
    max_upload_mb: int
    accepted_types: list[str]
    max_items: int
    version: str


class ExtractResponse(BaseModel):
    invoice: InvoiceDraft
    report: ValidationReport
    model: str


class ExportRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    invoice: InvoiceDraft
    reviewed: bool = False


class ErrorBody(BaseModel):
    code: str
    message: str
    hint: str | None = None
    fields: list[str] | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody
