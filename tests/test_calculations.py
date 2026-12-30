from app.schemas import InvoiceDraft, ItemDraft
from app.services.calculations import build_invoice, validate_invoice

def item(id_="r1", qty="2", price="1000", total="2000", desc="کالا", **kw):
    return ItemDraft(id=id_, description=desc, quantity=qty, unit_price=price, line_total=total, **kw)

def codes(report): return {i.code for i in report.issues}

def test_clean_invoice_has_no_open_issues():
    draft = InvoiceDraft(currency="IRT", items=[item("r1"), item("r2", "3", "500", "1500")], items_sum="3500", discount="500", tax_rate="10", tax="300", prepayment="100", payable="3200")
    report = validate_invoice(draft); assert report.open_count == 0 and report.computed.rows_sum == "3500" and report.computed.expected_tax == "300" and report.computed.expected_payable == "3200"

def test_row_mismatch_is_reported_with_expected_value():
    issue = next(i for i in validate_invoice(InvoiceDraft(currency="IRT", items=[item(total="2100")])).issues if i.code == "row.mismatch")
    assert issue.item_id == "r1" and issue.expected == "2000" and issue.actual == "2100" and issue.severity == "error"

def test_rounding_difference_is_not_a_mismatch():
    assert "row.mismatch" not in codes(validate_invoice(InvoiceDraft(currency="IRT", items=[item(qty="3", price="333.33", total="1000")])))

def test_fractional_quantity_rounding():
    assert "row.mismatch" not in codes(validate_invoice(InvoiceDraft(currency="IRT", items=[item(qty="2.5", price="1333", total="3333")])))

def test_two_unit_difference_is_a_mismatch(): assert "row.mismatch" in codes(validate_invoice(InvoiceDraft(currency="IRT", items=[item(total="2002")])))

def test_declared_sum_vs_rows_sum():
    issue = next(i for i in validate_invoice(InvoiceDraft(currency="IRT", items=[item()], items_sum="2500")).issues if i.code == "sum.mismatch"); assert issue.expected == "2000" and issue.actual == "2500"

def test_incomplete_rows_do_not_cause_false_sum_error():
    report = validate_invoice(InvoiceDraft(currency="IRT", items=[item("r1"), item("r2", total=None)], items_sum="2000")); assert "sum.mismatch" not in codes(report) and "row.missing_total" in codes(report) and report.computed.rows_sum_complete is False

def test_tax_mismatch_uses_discount_adjusted_base():
    issue = next(i for i in validate_invoice(InvoiceDraft(currency="IRT", items=[item()], items_sum="2000", discount="500", tax_rate="10", tax="200")).issues if i.code == "tax.mismatch"); assert issue.expected == "150"

def test_tax_rounding_half_up():
    report = validate_invoice(InvoiceDraft(currency="IRT", items=[item(qty="1", price="1005", total="1005")], items_sum="1005", tax_rate="9", tax="90")); assert "tax.mismatch" not in codes(report) and report.computed.expected_tax == "90"

def test_payable_mismatch():
    issue = next(i for i in validate_invoice(InvoiceDraft(currency="IRT", items=[item()], items_sum="2000", tax_rate="10", tax="200", payable="2300")).issues if i.code == "payable.mismatch"); assert issue.expected == "2200"

def test_unknown_tax_is_not_treated_as_zero():
    report = validate_invoice(InvoiceDraft(currency="IRT", items=[item()], items_sum="2000", payable="2000")); assert "payable.mismatch" not in codes(report) and "payable.unverified" in codes(report) and report.computed.expected_payable is None

def test_absent_discount_and_prepayment_are_reported_assumptions():
    report = validate_invoice(InvoiceDraft(currency="IRT", items=[item()], items_sum="2000", tax="0", payable="2000")); assert report.computed.assumed_zero == ["discount", "prepayment"] and "assumption.zero" in codes(report) and report.open_count == 0

def test_explicit_zero_is_not_an_assumption():
    assert validate_invoice(InvoiceDraft(currency="IRT", items=[item()], items_sum="2000", discount="0", prepayment="0", tax="0", payable="2000")).computed.assumed_zero == []

def test_invalid_number_is_reported_and_not_zero():
    invoice, issues = build_invoice(InvoiceDraft(currency="IRT", items=[item(price="12a")])); assert invoice.items[0].unit_price is None
    bad = next(i for i in issues if i.code == "value.invalid"); assert bad.field == "items.r1.unit_price" and bad.actual == "12a"

def test_uncertain_and_empty_description_are_warnings():
    report = validate_invoice(InvoiceDraft(currency="IRT", items=[item("r1", uncertain=True), item("r2", desc="  ")])); assert {"row.uncertain", "row.empty_description"} <= codes(report) and report.open_count >= 2

def test_missing_currency_is_info_only():
    report = validate_invoice(InvoiceDraft(items=[item()])); assert "currency.missing" in codes(report) and report.open_count == 0

def test_negative_values_warn():
    report = validate_invoice(InvoiceDraft(currency="IRT", items=[item(qty="-1", price="1000", total="-1000")])); assert "row.negative" in codes(report)

def test_tax_rate_out_of_range():
    report = validate_invoice(InvoiceDraft(currency="IRT", items=[item()], items_sum="2000", tax_rate="900")); assert "tax_rate.range" in codes(report)

def test_duplicate_or_missing_ids_are_made_unique():
    invoice, _ = build_invoice(InvoiceDraft(items=[item(""), item(""), item("r1"), item("r1")])); ids = [i.id for i in invoice.items]; assert len(set(ids)) == 4

def test_extracted_values_are_never_modified():
    invoice, _ = build_invoice(InvoiceDraft(currency="IRT", items=[item(total="2100")], items_sum="2100", tax_rate="10", tax="999", payable="1")); assert str(invoice.items[0].line_total) == "2100" and str(invoice.tax) == "999" and str(invoice.payable) == "1"

def test_persian_digits_in_draft_are_understood():
    assert validate_invoice(InvoiceDraft(currency="IRT", items=[item(qty="۲", price="۱٬۰۰۰", total="۲,۰۰۰")], items_sum="۲۰۰۰")).open_count == 0
