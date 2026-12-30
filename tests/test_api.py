import json
import os
import tempfile

import httpx

from tests.conftest import FAKE_KEY, MODEL_JSON, completion_response, jpeg_bytes, png_bytes

BASE_DRAFT = {
    "invoice_number": "1", "date": "1403/07/21", "vendor": "آریا", "buyer": "نمونه", "currency": "IRT",
    "items": [{"id": "r1", "code": "A", "description": "کابل", "quantity": "2", "unit": "عدد", "unit_price": "1000", "line_total": "2000", "uncertain": False}],
    "items_sum": "2000", "discount": None, "tax_rate": "10", "tax": "200", "prepayment": None, "payable": "2200",
}

def upload(client, data=None, name="receipt.png", mime="image/png"):
    return client.post("/api/extract", files={"file": (name, data or png_bytes(), mime)})

def error_code(response): return response.json()["error"]["code"]

def test_index_and_static_assets_are_served(client):
    page = client.get("/"); assert page.status_code == 200 and 'lang="fa"' in page.text and 'dir="rtl"' in page.text
    assert client.get("/healthz").json() == {"status": "ok"}; assert client.get("/static/fonts/Vazirmatn-FD-Regular.woff2").status_code == 200

def test_status_never_contains_the_key(client):
    body = client.get("/api/status").json(); assert body["configured"] and body["model"] == "google/gemini-2.5-flash"; assert FAKE_KEY not in json.dumps(body)

def test_status_reports_missing_key(make_client): assert make_client(openrouter_api_key=None).get("/api/status").json()["configured"] is False

def test_security_headers(client):
    r = client.get("/"); assert "default-src 'self'" in r.headers["content-security-policy"] and r.headers["x-content-type-options"] == "nosniff"
    assert client.get("/api/status").headers["cache-control"] == "no-store"

def test_unknown_api_path_is_json_error(client):
    r = client.get("/api/nothing"); assert r.status_code == 404 and error_code(r) == "not_found"

def test_extract_success_returns_draft_and_report(client):
    r = upload(client); assert r.status_code == 200; body = r.json()
    assert body["invoice"]["invoice_number"] == "1234" and len(body["invoice"]["items"]) == 2
    codes = {i["code"] for i in body["report"]["issues"]}; assert "row.mismatch" in codes and "row.uncertain" in codes
    assert body["report"]["open_count"] >= 2 and FAKE_KEY not in r.text

def test_extract_accepts_jpeg(client): assert upload(client, jpeg_bytes(), "x.jpg", "image/jpeg").status_code == 200

def test_missing_key_gives_controlled_503_and_no_upstream_call(make_client):
    def boom(_): raise AssertionError("no network without a key")
    r = upload(make_client(boom, openrouter_api_key=None)); assert r.status_code == 503 and error_code(r) == "api_key_missing"; assert ".env" in r.json()["error"]["hint"]

def test_invalid_upload_is_rejected_by_content_not_name(client):
    r = upload(client, b"just text", "fake.png", "image/png"); assert r.status_code == 422 and error_code(r) == "invalid_image"

def test_oversize_upload(make_client):
    r = upload(make_client(max_upload_mb=1), b"\x89PNG\r\n\x1a\n" + b"0" * (1024 * 1024 + 10)); assert r.status_code == 413 and error_code(r) in {"file_too_large", "payload_too_large"}

def test_missing_file_field(client):
    r = client.post("/api/extract"); assert r.status_code == 422 and error_code(r) == "invalid_request"

def test_upstream_failures_are_translated(make_client):
    r = upload(make_client(lambda _: httpx.Response(401, text="bad key sk-or-v1-abcdefghijk"))); assert r.status_code == 502 and error_code(r) == "upstream_auth"
    assert "sk-or" not in r.text and FAKE_KEY not in r.text
    r = upload(make_client(lambda _: httpx.Response(429))); assert r.status_code == 429 and error_code(r) == "upstream_rate_limit"
    r = upload(make_client(lambda _: completion_response("not json"))); assert r.status_code == 502 and error_code(r) == "bad_model_output"
    r = upload(make_client(lambda _: completion_response({"items": []}))); assert r.status_code == 422 and error_code(r) == "nothing_found"

def test_extract_rate_limit(make_client):
    c = make_client(rate_limit_extract_per_minute=2); assert upload(c).status_code == 200 and upload(c).status_code == 200
    r = upload(c); assert r.status_code == 429 and error_code(r) == "rate_limited" and "retry-after" in r.headers

def test_consecutive_documents_do_not_share_state(make_client):
    answers = iter([MODEL_JSON, {"vendor": "فروشگاه دوم", "items": [{"description": "فقط یک ردیف"}]}]); c = make_client(lambda _: completion_response(next(answers)))
    first, second = upload(c).json()["invoice"], upload(c).json()["invoice"]
    assert first["vendor"] == "فروشگاه آریا" and len(first["items"]) == 2
    assert second["vendor"] == "فروشگاه دوم" and len(second["items"]) == 1 and second["invoice_number"] is None and second["tax"] is None

def test_no_upload_files_are_left_on_disk(make_client, tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path)); c = make_client(); assert upload(c, png_bytes(size=(1600, 2000), color="red")).status_code == 200; assert os.listdir(tmp_path) == []

def test_validate_endpoint(client):
    r = client.post("/api/validate", json={**BASE_DRAFT, "tax": "999"}); assert r.status_code == 200 and "tax.mismatch" in {i["code"] for i in r.json()["issues"]}
    assert client.post("/api/validate", json=BASE_DRAFT).json()["open_count"] == 0

def test_validate_accepts_json_numbers_and_nulls(client):
    draft = {**BASE_DRAFT, "tax_rate": 10, "tax": 200, "payable": 2200, "items_sum": 2000, "vendor": None}; assert client.post("/api/validate", json=draft).status_code == 200

def test_validate_reports_garbage_numbers_without_failing(client):
    body = client.post("/api/validate", json={**BASE_DRAFT, "payable": "abc"}).json(); assert any(i["code"] == "value.invalid" and i["field"] == "payable" for i in body["issues"])

def test_validate_rejects_too_many_items(make_client):
    c = make_client(max_items=3); draft = {**BASE_DRAFT, "items": [BASE_DRAFT["items"][0]] * 4}; r = c.post("/api/validate", json=draft); assert r.status_code == 422 and error_code(r) == "too_many_items"

def test_validate_rejects_oversized_fields_without_echoing_them(client):
    r = client.post("/api/validate", json={**BASE_DRAFT, "vendor": "x" * 5000}); assert r.status_code == 422 and "xxxxx" not in r.text

def export(client, kind, draft=None, reviewed=False): return client.post(f"/api/export/{kind}", json={"invoice": draft or BASE_DRAFT, "reviewed": reviewed})

def test_pdf_export(client):
    r = export(client, "pdf", reviewed=True); assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF-") and b"%%EOF" in r.content[-32:] and 'filename="factor_1403-07-21.pdf"' in r.headers["content-disposition"]

def test_csv_tsv_and_moadian_exports(client):
    csv_r = export(client, "csv"); assert csv_r.status_code == 200 and csv_r.content.startswith(b"\xef\xbb\xbf")
    assert export(client, "tsv").text.count("\r\n") == 1
    m = export(client, "moadian"); assert m.status_code == 200 and "moadian-rial" in m.headers["content-disposition"] and "10000" in m.content.decode("utf-8")

def test_export_uses_the_edited_values(client):
    edited = {**BASE_DRAFT, "vendor": "نام ویرایش‌شده", "items": [{**BASE_DRAFT["items"][0], "description": "شرح جدید"}]}; text = export(client, "csv", edited).content.decode("utf-8")
    assert "شرح جدید" in text and "نام ویرایش‌شده" in text

def test_moadian_needs_currency(client):
    r = export(client, "moadian", {**BASE_DRAFT, "currency": None}); assert r.status_code == 422 and error_code(r) == "currency_required" and "واحد پول" in r.json()["error"]["hint"]
    assert export(client, "csv", {**BASE_DRAFT, "currency": None}).status_code == 200

def test_export_refuses_unreadable_numbers_and_names_the_fields(client):
    r = export(client, "csv", {**BASE_DRAFT, "tax": "12x"}); assert r.status_code == 422 and error_code(r) == "invalid_values" and r.json()["error"]["fields"] == ["tax"]

def test_export_needs_rows(client):
    r = export(client, "pdf", {**BASE_DRAFT, "items": []}); assert r.status_code == 422 and error_code(r) == "no_items"

def test_pdf_failure_is_reported_not_faked_as_success(client, monkeypatch):
    import app.main as main
    def broken(*_a, **_k):
        from app.errors import ExportError
        raise ExportError("pdf_failed", "ساخت PDF انجام نشد.", status_code=500)
    monkeypatch.setattr(main, "render_invoice_pdf", broken); r = export(client, "pdf")
    assert r.status_code == 500 and error_code(r) == "pdf_failed" and r.headers["content-type"].startswith("application/json")

def test_unknown_export_kind(client): assert client.post("/api/export/docx", json={"invoice": BASE_DRAFT}).status_code == 422

def test_unexpected_server_errors_do_not_leak_details(client, monkeypatch):
    import app.main as main
    def explode(*_a, **_k): raise RuntimeError(f"secret detail {FAKE_KEY}")
    monkeypatch.setattr(main, "validate_invoice", explode); safe = client.__class__(client.app, raise_server_exceptions=False); r = safe.post("/api/validate", json=BASE_DRAFT)
    assert r.status_code == 500 and error_code(r) == "internal_error" and FAKE_KEY not in r.text and "secret detail" not in r.text
