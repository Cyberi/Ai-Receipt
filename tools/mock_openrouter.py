"""Local OpenRouter-compatible mock server. No API key or credits are used.

Run: python tools/mock_openrouter.py
Then set OPENROUTER_BASE_URL=http://127.0.0.1:9000 and OPENROUTER_API_KEY=mock.
Switch modes with GET /__mode/{ok|slow|error|auth|garbage|long}.
"""

from __future__ import annotations
import asyncio
import json
import os
import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse

app = FastAPI()
STATE = {"mode": "ok"}
SAMPLE = {
    "invoice_number": "۸۴۲۷", "date": "۱۴۰۳/۰۷/۲۱",
    "vendor": "شرکت نوین‌شبکه پارس", "buyer": "دفتر مهندسی آرمان", "currency": "تومان",
    "items": [
        {"code":"CB-306","description":"کابل شبکه CAT6 حلقه ۳۰۵ متری","quantity":2,"unit":"حلقه","unit_price":4850000,"line_total":9700000,"uncertain":False},
        {"code":"PP-24","description":"پچ پنل ۲۴ پورت","quantity":3,"unit":"عدد","unit_price":1260000,"line_total":3780000,"uncertain":False},
        {"code":"SW-2428","description":"سوئیچ ۲۴ پورت گیگابیت مدیریتی","quantity":1,"unit":"عدد","unit_price":18500000,"line_total":18500000,"uncertain":False},
        {"code":"RJ-100","description":"کانکتور RJ45 بسته ۱۰۰ تایی","quantity":4,"unit":"بسته","unit_price":790000,"line_total":3260000,"uncertain":False},
        {"code":"RK-9U","description":"رک دیواری ۹ یونیت","quantity":1,"unit":"عدد","unit_price":6900000,"line_total":6900000,"uncertain":False},
        {"code":None,"description":"هزینه نصب و راه‌اندازی","quantity":1,"unit":"خدمت","unit_price":5000000,"line_total":5000000,"uncertain":True},
    ],
    "items_sum":47040000,"discount":2000000,"tax_rate":10,"tax":4504000,"prepayment":10000000,"payable":39544000
}

@app.get("/__mode/{mode}")
async def set_mode(mode: str):
    STATE["mode"] = mode
    return {"mode": mode}

@app.post("/chat/completions")
async def completions():
    mode = STATE["mode"]
    if mode == "slow": await asyncio.sleep(float(os.environ.get("MOCK_DELAY", "8")))
    if mode == "error": return JSONResponse({"error":{"message":"mock server error"}}, status_code=500)
    if mode == "auth": return JSONResponse({"error":{"message":"mock auth error"}}, status_code=401)
    if mode == "garbage":
        text = "not valid JSON"
    elif mode == "long":
        text = json.dumps({**SAMPLE,"items":SAMPLE["items"] * 4}, ensure_ascii=False)
    else:
        text = json.dumps(SAMPLE, ensure_ascii=False)
    return {"choices":[{"message":{"role":"assistant","content":text},"finish_reason":"stop"}]}

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("MOCK_PORT","9000")))
