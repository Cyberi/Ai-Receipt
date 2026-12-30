"""PDF export (real text, real fonts — not a screenshot).

Persian shaping and bidirectional ordering are done by HarfBuzz through
``fpdf2``; the font is the bundled Vazirmatn (Farsi-digit build). The table
header repeats on every page and rows never split across pages.
"""

from __future__ import annotations

import logging
import re
from decimal import Decimal
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import Align, TableBordersLayout, XPos, YPos
from fpdf.fonts import FontFace

from app.config import BASE_DIR
from app.errors import ExportError
from app.schemas import Invoice, Issue
from app.utils.numbers import dec_str, format_amount

logger = logging.getLogger(__name__)

FONT_DIR = BASE_DIR / "assets" / "fonts"
_REGULAR = FONT_DIR / "Vazirmatn-FD-Regular.ttf"
_BOLD = FONT_DIR / "Vazirmatn-FD-Bold.ttf"

PINE = (22, 59, 53)
GREEN = (47, 116, 104)
INK = (31, 45, 42)
MUTED = (85, 101, 95)
LINE = (213, 222, 217)
WASH = (234, 240, 237)
BRASS = (180, 138, 74)
AMBER_TEXT = (122, 78, 8)
AMBER_FILL = (251, 241, 219)

_STRIP_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]")
_MAX_CELL = 400
_MAX_FIELD = 140
_MARGIN = 14.0

DISCLAIMER = "اطلاعات از روی تصویر سند استخراج و توسط کاربر ویرایش شده است؛ این برگه سند رسمی یا امضای دیجیتال نیست."


def _clean(value: str | None, limit: int = _MAX_FIELD) -> str:
    if not value:
        return ""
    text = _STRIP_RE.sub("", value).replace("\n", " ").strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _amount(value: Decimal | None) -> str:
    return format_amount(value) if value is not None else "—"


class _InvoiceDocument(FPDF):
    def __init__(self, total_pages: int | None) -> None:
        super().__init__(orientation="P", unit="mm", format="A4")
        self._total_pages = total_pages
        self.set_margins(_MARGIN, _MARGIN, _MARGIN)
        self.set_auto_page_break(auto=True, margin=20)
        self.add_font("Vazir", "", str(_REGULAR))
        self.add_font("Vazir", "B", str(_BOLD))
        self.set_text_shaping(True)
        self.set_title("برگه بازبینی صورتحساب")
        self.set_creator("AI Receipt & Invoice Review Desk")

    def footer(self) -> None:
        self.set_y(-14)
        self.set_draw_color(*LINE)
        self.line(_MARGIN, self.get_y() - 1, self.w - _MARGIN, self.get_y() - 1)
        self.set_font("Vazir", "", 8)
        self.set_text_color(*MUTED)
        width = self.w - 2 * _MARGIN
        page = f"صفحه {self.page_no()}" + (f" از {self._total_pages}" if self._total_pages else "")
        self.set_x(_MARGIN)
        self.cell(width - 32, 5, DISCLAIMER, align=Align.R, new_x=XPos.RIGHT, new_y=YPos.TOP)
        self.cell(32, 5, page, align=Align.L)


def _rtl(values: list, widths: list[float], aligns: list[str]) -> tuple[list, list, list]:
    """Tables are declared in reading order (right first); fpdf2 lays out left to right."""
    return values[::-1], widths[::-1], aligns[::-1]


def _render(
    invoice: Invoice,
    *,
    reviewed: bool,
    issues: list[Issue],
    total_pages: int | None,
) -> tuple[bytes, int]:
    pdf = _InvoiceDocument(total_pages)
    pdf.add_page()
    width = pdf.w - 2 * _MARGIN

    # ---- header -------------------------------------------------------
    badge_w = 40.0
    top = pdf.get_y()
    pdf.set_xy(_MARGIN, top + 1)
    badge_text = "بازبینی شد" if reviewed else "پیش‌نویس · بازبینی نشده"
    if reviewed:
        pdf.set_draw_color(*GREEN)
        pdf.set_text_color(*GREEN)
    else:
        pdf.set_draw_color(*BRASS)
        pdf.set_text_color(*AMBER_TEXT)
    pdf.set_font("Vazir", "B", 9)
    pdf.set_line_width(0.4)
    pdf.cell(badge_w, 8, badge_text, border=1, align=Align.C)
    pdf.set_line_width(0.2)

    pdf.set_xy(_MARGIN + badge_w + 4, top)
    pdf.set_text_color(*PINE)
    pdf.set_font("Vazir", "B", 16)
    vendor = _clean(invoice.vendor) or "فروشنده مشخص نشده"
    pdf.multi_cell(
        width - badge_w - 4, 9, vendor, align=Align.R, new_x=XPos.LMARGIN, new_y=YPos.NEXT
    )
    pdf.ln(1)
    pdf.set_draw_color(*PINE)
    pdf.set_line_width(0.5)
    y = pdf.get_y()
    pdf.line(_MARGIN, y, pdf.w - _MARGIN, y)
    pdf.set_draw_color(*BRASS)
    pdf.set_line_width(0.9)
    pdf.line(pdf.w - _MARGIN - 28, y, pdf.w - _MARGIN, y)
    pdf.set_line_width(0.2)
    pdf.ln(4)

    # ---- meta ---------------------------------------------------------
    currency = invoice.currency.label if invoice.currency else "مشخص نشده"
    meta = [
        ["شماره صورتحساب", _clean(invoice.invoice_number) or "—", "تاریخ", _clean(invoice.date) or "—"],
        ["خریدار", _clean(invoice.buyer) or "—", "واحد پول", currency],
    ]  # fmt: skip
    widths = [30.0, 66.0, 20.0, width - 116.0]
    pdf.set_font("Vazir", "", 10)
    pdf.set_text_color(*INK)
    with pdf.table(
        col_widths=widths[::-1],
        borders_layout=TableBordersLayout.NONE,
        first_row_as_headings=False,
        line_height=6,
        text_align=Align.R,
        align=Align.C,
    ) as table:
        for line in meta:
            row = table.row()
            for index, cell in enumerate(line[::-1]):
                label = index in (1, 3)
                row.cell(
                    cell,
                    style=FontFace(color=MUTED if label else INK, emphasis=None if label else "B"),
                )
    pdf.ln(4)

    # ---- items --------------------------------------------------------
    headings = ["ردیف", "کد", "شرح", "تعداد", "واحد", "قیمت واحد", "جمع ردیف"]
    col_w = [13.0, 22.0, 0.0, 16.0, 16.0, 28.0, 30.0]
    col_w[2] = width - sum(col_w)
    aligns = ["C", "R", "R", "R", "R", "R", "R"]
    r_head, r_widths, r_aligns = _rtl(headings, col_w, aligns)

    pdf.set_font("Vazir", "", 9.5)
    pdf.set_draw_color(*LINE)
    with pdf.table(
        col_widths=tuple(r_widths),
        text_align=tuple(r_aligns),
        borders_layout=TableBordersLayout.HORIZONTAL_LINES,
        headings_style=FontFace(emphasis="B", color=PINE, fill_color=WASH),
        line_height=5.6,
        padding=(1.2, 1.6),
    ) as table:
        head = table.row()
        for text in r_head:
            head.cell(text)
        for index, item in enumerate(invoice.items, start=1):
            cells = [
                str(index),
                _clean(item.code, 40) or "",
                _clean(item.description, _MAX_CELL) or "—",
                dec_str(item.quantity) or "",
                _clean(item.unit, 30),
                _amount(item.unit_price) if item.unit_price is not None else "",
                _amount(item.line_total) if item.line_total is not None else "",
            ]
            row = table.row()
            for text in cells[::-1]:
                row.cell(text)
    pdf.ln(5)

    # ---- totals -------------------------------------------------------
    if pdf.get_y() > pdf.h - 85:
        pdf.add_page()
    pdf.set_font("Vazir", "", 9)
    pdf.set_text_color(*MUTED)
    caption = f"مبالغ به {invoice.currency.label}" if invoice.currency else "واحد پول مشخص نشده است"
    pdf.cell(width, 5, caption, align=Align.L, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_text_color(*INK)
    pdf.set_font("Vazir", "", 10)

    rate = f" ({dec_str(invoice.tax_rate)}٪)" if invoice.tax_rate is not None else ""
    lines = [
        ("جمع اقلام", _amount(invoice.items_sum), False),
        ("تخفیف", _amount(invoice.discount), False),
        (f"مالیات و عوارض{rate}", _amount(invoice.tax), False),
        ("پیش‌پرداخت", _amount(invoice.prepayment), False),
        ("مبلغ قابل پرداخت", _amount(invoice.payable), True),
    ]
    with pdf.table(
        col_widths=(30.0, 70.0),
        text_align=("R", "R"),
        borders_layout=TableBordersLayout.HORIZONTAL_LINES,
        first_row_as_headings=False,
        line_height=6.2,
        padding=(1.3, 1.8),
        width=100,
        align=Align.L,
    ) as table:
        for label, value, strong in lines:
            row = table.row()
            style = (
                FontFace(emphasis="B", size_pt=11.5, color=PINE, fill_color=WASH)
                if strong
                else None
            )
            row.cell(value, style=style)
            row.cell(label, style=style)

    # ---- open items ---------------------------------------------------
    open_issues = [i for i in issues if i.severity in ("error", "warning")]
    if open_issues:
        pdf.ln(6)
        pdf.set_font("Vazir", "B", 10)
        pdf.set_text_color(*AMBER_TEXT)
        pdf.cell(
            width, 6, "موارد باز هنگام صدور", align=Align.R, new_x=XPos.LMARGIN, new_y=YPos.NEXT
        )
        pdf.set_font("Vazir", "", 9)
        pdf.set_text_color(*INK)
        pdf.set_fill_color(*BRASS)
        for issue in open_issues[:30]:
            start_y = pdf.get_y()
            if start_y > pdf.h - 30:
                pdf.add_page()
                start_y = pdf.get_y()
            pdf.set_x(_MARGIN)
            pdf.multi_cell(
                width - 5,
                5.2,
                _clean(issue.message, 260),
                align=Align.R,
                new_x=XPos.LMARGIN,
                new_y=YPos.NEXT,
            )
            pdf.rect(pdf.w - _MARGIN - 1.6, start_y + 1.8, 1.6, 1.6, style="F")

    return bytes(pdf.output()), pdf.page_no()


def render_invoice_pdf(
    invoice: Invoice, *, reviewed: bool = False, issues: list[Issue] | None = None
) -> bytes:
    """Return the PDF bytes, or raise :class:`ExportError` with a clear message."""
    for font in (_REGULAR, _BOLD):
        if not Path(font).is_file():
            logger.error("PDF font missing: %s", font)
            raise ExportError(
                "pdf_failed",
                "ساخت PDF انجام نشد؛ فونت لازم پیدا نشد.",
                hint="پوشه app/assets/fonts را بررسی کنید.",
                status_code=500,
            )
    try:
        _, pages = _render(invoice, reviewed=reviewed, issues=issues or [], total_pages=None)
        data, _ = _render(invoice, reviewed=reviewed, issues=issues or [], total_pages=pages)
    except Exception as exc:
        logger.exception("PDF generation failed")
        raise ExportError(
            "pdf_failed",
            "ساخت PDF انجام نشد.",
            hint="اطلاعات را بررسی کنید و دوباره تلاش کنید.",
            status_code=500,
        ) from exc
    return data
