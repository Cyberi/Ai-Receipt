import csv
import io
from decimal import Decimal
import pytest
from app.errors import ExportError
from app.schemas import Currency, Invoice, Item
from app.services import exports

def make_invoice(currency=Currency.IRT, **kw) -> Invoice:
    items = kw.pop("items", None) or [Item(id="r1", code="A-1", description="کابل، شبکه", quantity=Decimal(2), unit="عدد", unit_price=Decimal(1000), line_total=Decimal(2000)), Item(id="r2", code=None, description='سوکت "ویژه"\nخط دوم', quantity=Decimal("1.5"), unit="متر", unit_price=Decimal(500), line_total=Decimal(750))]
    base = dict(invoice_number="INV-1", date="1403/07/21", vendor="آریا", buyer="نمونه", currency=currency, items=items, items_sum=Decimal(2750), discount=Decimal(50), tax_rate=Decimal(9), tax=Decimal(243), prepayment=None, payable=Decimal(2943)); base.update(kw); return Invoice(**base)

def parse(data: bytes):
    text = data.decode("utf-8"); assert text.startswith("\ufeff"); return list(csv.reader(io.StringIO(text[1:])))

def test_items_csv_has_bom_and_roundtrips_quotes_commas_newlines():
    rows = parse(exports.items_csv(make_invoice())); assert rows[0] == exports.ITEMS_HEADER and rows[1][7] == "کابل، شبکه" and rows[2][7] == 'سوکت "ویژه"\nخط دوم'
    assert rows[1][8:] == ["2", "عدد", "1000", "2000"] and rows[2][8] == "1.5"

def test_items_csv_uses_crlf_lines(): assert "\r\n" in exports.items_csv(make_invoice()).decode("utf-8")

@pytest.mark.parametrize("text", ["=1+1", "+SUM(A1)", "-2+3", "@cmd", "\t=1", '  =HYPERLINK("x")', "＝1+1"])
def test_formula_injection_is_defused(text): assert exports.safe_text(text).startswith("'")

def test_plain_text_is_untouched():
    for ok in ["کالا", "A-1", "1403/07/21", "10% تخفیف"]: assert exports.safe_text(ok) == ok

def test_bidi_and_control_characters_are_removed(): assert exports.safe_text("a\u202eb\x00c") == "abc"

def test_formula_in_description_does_not_reach_any_export():
    item = Item(id="r1", description="=cmd|' /C calc'!A0", unit_price=Decimal(1), line_total=Decimal(1)); invoice = make_invoice(items=[item], vendor="@evil")
    assert parse(exports.items_csv(invoice))[1][7].startswith("'=") and parse(exports.items_csv(invoice))[1][2].startswith("'@")
    assert parse(exports.moadian_helper_csv(invoice))[1][6].startswith("'=") and exports.tsv_text(invoice).split("\r\n")[1].split("\t")[2].startswith("'=")

def test_tsv_cells_can_not_break_the_grid():
    item = Item(id="r1", description="a\tb\nc", unit_price=Decimal(5), line_total=Decimal(5)); line = exports.tsv_text(make_invoice(items=[item])).split("\r\n")
    assert len(line) == 2 and line[1].split("\t")[2] == "a b c" and len(line[1].split("\t")) == len(exports.TSV_HEADER)

def test_tsv_numbers_are_plain_for_excel(): assert exports.tsv_text(make_invoice()).split("\r\n")[1].split("\t")[3:] == ["2", "عدد", "1000", "2000"]

def test_moadian_toman_is_multiplied_once():
    rows = parse(exports.moadian_helper_csv(make_invoice(Currency.IRT))); assert rows[0] == exports.MOADIAN_HEADER; first = rows[1]
    assert first[9] == "10000" and first[10] == "20000" and first[11] == "500" and first[13] == "2430" and first[15] == "29430" and first[12] == "9"

def test_moadian_rial_is_not_converted():
    first = parse(exports.moadian_helper_csv(make_invoice(Currency.IRR)))[1]; assert first[9] == "1000" and first[10] == "2000" and first[15] == "2943"

def test_moadian_invoice_totals_only_on_first_row():
    rows = parse(exports.moadian_helper_csv(make_invoice())); assert all(cell == "" for cell in rows[2][11:])

def test_moadian_unknown_amounts_stay_empty_not_zero(): assert parse(exports.moadian_helper_csv(make_invoice()))[1][14] == ""

def test_moadian_refuses_unknown_currency():
    with pytest.raises(ExportError) as err: exports.moadian_helper_csv(make_invoice(currency=None))
    assert err.value.code == "currency_required"

def test_moadian_fractional_rial_rounds_half_up_explicitly():
    item = Item(id="r1", description="x", unit_price=Decimal("0.25"), line_total=Decimal("0.25")); first = parse(exports.moadian_helper_csv(make_invoice(items=[item])))[1]; assert first[9] == "3"

def test_export_basename_is_ascii_safe():
    assert exports.export_basename(make_invoice(date="۱۴۰۳/۰۷/۲۱")) == "factor_1403-07-21" and exports.export_basename(make_invoice(date="../../etc/passwd")) == "factor_etc-passwd" and exports.export_basename(make_invoice(date=None)) == "factor_undated"
