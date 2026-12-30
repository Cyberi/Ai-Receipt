"""Small browser smoke test against the local mock server.

Generate the sample invoice first, then run the app and mock server as in README.md.
"""
from __future__ import annotations
from pathlib import Path
from playwright.sync_api import sync_playwright

APP = "http://127.0.0.1:8000"
SAMPLE = Path(__file__).with_name("sample_invoice.png")

def main() -> int:
    failures = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width":1440,"height":900})
        page.on("pageerror", lambda error: failures.append(str(error)))
        page.goto(APP)
        page.wait_for_selector("#view-empty", state="visible")
        page.set_input_files("#file-input", str(SAMPLE))
        page.wait_for_selector("#panel-review", state="visible", timeout=30000)
        if page.locator("#ledger-body .row").count() != 6:
            failures.append("expected 6 extracted rows")
        if page.get_attribute("#doc-img", "src") is None:
            failures.append("document preview did not load")
        if "Vahid" in page.content():
            failures.append("unexpected personal string in UI")
        browser.close()
    print("PASS browser smoke test" if not failures else "FAIL: " + "; ".join(failures))
    return int(bool(failures))

if __name__ == "__main__":
    raise SystemExit(main())
