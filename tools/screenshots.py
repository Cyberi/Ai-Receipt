"""Capture a desktop and mobile review screen from the local mock.

Generate tools/sample_invoice.png first; see README.md for setup.
"""
from __future__ import annotations
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

APP = "http://127.0.0.1:8000"
SAMPLE = Path(__file__).with_name("sample_invoice.png")

def main(out: str):
    target = Path(out)
    target.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, size in (("desktop",(1440,900)),("mobile",(390,844))):
            page = browser.new_page(viewport={"width":size[0],"height":size[1]})
            page.goto(APP)
            page.wait_for_selector("#view-empty", state="visible")
            page.set_input_files("#file-input", str(SAMPLE))
            page.wait_for_selector("#panel-review", state="visible", timeout=30000)
            page.screenshot(path=str(target/f"review-{name}.png"), full_page=True)
        browser.close()

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv)>1 else "screenshots")
