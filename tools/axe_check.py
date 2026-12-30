"""Accessibility smoke audit using axe-core.

Provide AXE_JS pointing at axe.min.js, e.g. npm pack axe-core then extract it.
"""
from __future__ import annotations
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

APP = "http://127.0.0.1:8000"
AXE = Path(os.environ.get("AXE_JS","axe.min.js")).read_text(encoding="utf-8")

def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width":1440,"height":900})
        page.goto(APP)
        page.wait_for_selector("#view-empty", state="visible")
        page.add_script_tag(content=AXE)
        result = page.evaluate("() => axe.run(document, {runOnly: {type:'tag', values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}})")
        print(f"{len(result['violations'])} axe violation(s); {len(result['passes'])} rules passed")
        for violation in result["violations"]:
            print(violation["id"], violation["help"])
        browser.close()
    return int(bool(result["violations"]))

if __name__ == "__main__":
    raise SystemExit(main())
