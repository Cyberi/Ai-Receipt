"""Generate a synthetic Persian invoice image for demo and browser tests.

Usage: python tools/make_sample_invoice.py tools/sample_invoice.png
"""

from __future__ import annotations
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
REGULAR = ROOT / "app/static/fonts/Vazirmatn-FD-Regular.woff2"
BOLD = ROOT / "app/static/fonts/Vazirmatn-FD-Bold.woff2"
ROWS = [
    ("CB-306", "کابل شبکه CAT6 حلقه ۳۰۵ متری", "2", "حلقه", "4850000", "9700000"),
    ("PP-24", "پچ پنل ۲۴ پورت", "3", "عدد", "1260000", "3780000"),
    ("SW-2428", "سوئیچ ۲۴ پورت گیگابیت مدیریتی", "1", "عدد", "18500000", "18500000"),
    ("RJ-100", "کانکتور RJ45 بسته ۱۰۰ تایی", "4", "بسته", "790000", "3160000"),
    ("RK-9U", "رک دیواری ۹ یونیت", "1", "عدد", "6900000", "6900000"),
    ("", "هزینه نصب و راه‌اندازی", "1", "خدمت", "5000000", "5000000"),
]

def main(out: str) -> None:
    rows = "".join(f"<tr><td>{i}</td><td dir=ltr>{c}</td><td>{d}</td><td>{q}</td><td>{u}</td><td dir=ltr>{p}</td><td dir=ltr>{t}</td></tr>" for i,(c,d,q,u,p,t) in enumerate(ROWS,1))
    page_html = f"""<html lang="fa" dir="rtl"><meta charset="utf-8"><style>
@font-face{{font-family:V;src:url('{REGULAR.as_uri()}')}}@font-face{{font-family:V;src:url('{BOLD.as_uri()}');font-weight:700}}
body{{margin:0;padding:55px;width:1000px;box-sizing:border-box;font:22px/1.7 V;background:white;color:#222}}
header{{display:flex;justify-content:space-between;border-bottom:3px solid;padding-bottom:12px}}h1{{font-size:34px;margin:0}}
.meta{{display:grid;grid-template-columns:1fr 1fr;margin:22px 0}}table{{width:100%;border-collapse:collapse;margin-top:12px}}
td,th{{border:1px solid #444;padding:7px;text-align:center}}th{{background:#eee}}td:nth-child(3){{text-align:right}}
.tot{{width:55%;margin:26px 0 0 auto}}.tot td{{text-align:right}}.foot{{margin-top:55px;display:flex;justify-content:space-between}}
</style><body><header><div><h1>پیش‌فاکتور فروش</h1>شرکت نوین‌شبکه پارس</div><div>شماره: ۸۴۲۷<br>تاریخ: ۱۴۰۳/۰۷/۲۱</div></header>
<div class="meta"><div>خریدار: دفتر مهندسی آرمان</div><div>شماره اقتصادی: 411234567890</div><div>نشانی: تهران، خیابان ولیعصر</div><div>تلفن: 021-88001234</div></div>
<table><tr><th>ردیف</th><th>کد کالا</th><th>شرح کالا / خدمات</th><th>تعداد</th><th>واحد</th><th>فی (تومان)</th><th>مبلغ کل (تومان)</th></tr>{rows}</table>
<table class="tot"><tr><td>جمع کل</td><td>47,040,000</td></tr><tr><td>تخفیف</td><td>2,000,000</td></tr><tr><td>مالیات ۱۰٪</td><td>4,504,000</td></tr><tr><td>پیش‌پرداخت</td><td>10,000,000</td></tr><tr><td><b>قابل پرداخت</b></td><td><b>39,544,000</b></td></tr></table><div class="foot"><span>مهر فروشنده</span><span>مهر خریدار</span></div></body></html>"""
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1000, "height": 1000})
        page.set_content(page_html)
        page.screenshot(path=out, full_page=True)
        browser.close()

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "tools/sample_invoice.png")
