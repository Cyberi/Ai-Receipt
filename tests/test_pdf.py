import shutil
import subprocess
from decimal import Decimal

import pytest

from app.errors import ExportError
from app.schemas import Currency, Invoice, Issue, Item
from app.services import pdf as pdf_module
from app.services.pdf import render_invoice_pdf


def invoice(n=3, **kw) -> Invoice:
    items = [
        Item(id=f"r{i}", code=f"K-{i}", description=f"کابل شبکه شماره {i}", quantity=Decimal(2), unit="عدد",
             unit_price=Decimal(1250000), line_total=Decimal(2500000))
        for i in range(1, n + 1)
    ]  # fmt: skip
    base = dict(invoice_number="INV-12", date="1403/07/21", vendor="شرکت آریا (Aria)", buyer="نمونه",
                currency=Currency.IRT, items=items, items_sum=Decimal(2500000 * n), tax_rate=Decimal(10),
                tax=Decimal(250000 * n), payable=Decimal(2750000 * n))  # fmt: skip
    base.update(kw)
    return Invoice(**base)


def pages(data: bytes) -> int:
    return data.count(b"/Type /Page\n") or data.count(b"/Type /Page ") or data.count(b"/Type/Page")


def test_pdf_is_a_real_pdf_with_embedded_font():
    data = render_invoice_pdf(invoice(), reviewed=True)
    assert data.startswith(b"%PDF-") and b"/FontFile2" in data and b"Vazirmatn" in data


def test_many_rows_paginate():
    small, big = render_invoice_pdf(invoice(3)), render_invoice_pdf(invoice(120))
    assert pages(big) > pages(small) >= 1


def test_hostile_content_does_not_break_rendering():
    nasty = Item(id="r1", code="C" * 300, description="X" * 900 + " " + "ا" * 500, unit="u" * 100,
                 quantity=Decimal("123456789012.123456"), unit_price=Decimal(10**17), line_total=Decimal(10**17))  # fmt: skip
    data = render_invoice_pdf(
        invoice(items=[nasty], vendor="\u202e" + "فروشگاه " * 60, buyer="a\x00b")
    )
    assert data.startswith(b"%PDF-")


def test_open_issues_are_printed_and_status_changes():
    issues = [Issue(code="row.mismatch", severity="error", message="مغایرت تست")]
    with_issues = render_invoice_pdf(invoice(), reviewed=False, issues=issues)
    assert len(with_issues) > len(render_invoice_pdf(invoice(), reviewed=False))


@pytest.mark.skipif(shutil.which("pdftotext") is None, reason="poppler not installed")
def test_text_layer_contains_the_values(tmp_path):
    path = tmp_path / "x.pdf"
    path.write_bytes(render_invoice_pdf(invoice(2), reviewed=True))
    text = subprocess.run(
        ["pdftotext", str(path), "-"], capture_output=True, text=True, check=True
    ).stdout
    assert "INV-12" in text and "Aria" in text
    assert "۵,۰۰۰,۰۰۰" in text or "5,000,000" in text  # items sum, Farsi digits via the font


def test_missing_font_is_a_controlled_error(monkeypatch, tmp_path):
    monkeypatch.setattr(pdf_module, "_REGULAR", tmp_path / "missing.ttf")
    with pytest.raises(ExportError) as err:
        render_invoice_pdf(invoice())
    assert err.value.code == "pdf_failed"


def test_rendering_failure_is_wrapped(monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("layout exploded")

    monkeypatch.setattr(pdf_module, "_render", boom)
    with pytest.raises(ExportError) as err:
        render_invoice_pdf(invoice())
    assert err.value.code == "pdf_failed" and "layout exploded" not in err.value.message
