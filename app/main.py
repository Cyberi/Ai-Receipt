"""FastAPI application: routes, security headers and error handling.

Run with ``uvicorn app.main:app``. All OpenRouter traffic happens here, on the
server; the browser never sees the API key.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Literal

import httpx
from fastapi import FastAPI, File, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import APP_VERSION, BASE_DIR, Settings, get_settings
from app.errors import AppError, ExportError, api_key_missing
from app.logging_setup import configure_logging, install_redaction
from app.schemas import (
    ErrorBody,
    ErrorResponse,
    ExportRequest,
    ExtractResponse,
    Invoice,
    InvoiceDraft,
    StatusResponse,
    ValidationReport,
)
from app.services import exports
from app.services.calculations import build_invoice, validate_invoice
from app.services.extraction import extract_invoice
from app.services.openrouter import OpenRouterClient
from app.services.pdf import render_invoice_pdf
from app.utils.images import ACCEPTED_LABELS, prepare_image
from app.utils.ratelimit import SlidingWindowLimiter

logger = logging.getLogger("app")

CSP = (
    "default-src 'self'; img-src 'self' blob: data:; style-src 'self'; script-src 'self'; "
    "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; "
    "frame-ancestors 'none'; form-action 'self'"
)
_JSON_BODY_LIMIT = 1024 * 1024  # 1 MB is far more than any invoice draft


def _error_response(error: AppError) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorBody(
            code=error.code, message=error.message, hint=error.hint, fields=error.fields
        )
    )
    return JSONResponse(
        body.model_dump(exclude_none=True), status_code=error.status_code, headers=error.headers
    )


def _client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def create_app(
    settings: Settings | None = None,
    *,
    openrouter_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        install_redaction()
        if not settings.api_key_configured:
            logger.warning("OPENROUTER_API_KEY is not set; extraction is disabled.")
        yield

    app = FastAPI(
        title="AI Receipt & Invoice Review Desk",
        version=APP_VERSION,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.openrouter = OpenRouterClient(settings, transport=openrouter_transport)
    app.state.extract_limiter = SlidingWindowLimiter(settings.rate_limit_extract_per_minute)
    app.state.api_limiter = SlidingWindowLimiter(settings.rate_limit_api_per_minute)
    app.state.extract_slots = asyncio.Semaphore(settings.max_concurrent_extractions)

    templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

    # ------------------------------------------------------------------
    # middleware
    # ------------------------------------------------------------------
    @app.middleware("http")
    async def guard(request: Request, call_next):
        length = request.headers.get("content-length")
        if length and length.isdigit():
            is_upload = request.url.path == "/api/extract"
            limit = settings.max_upload_bytes + 512 * 1024 if is_upload else _JSON_BODY_LIMIT
            if int(length) > limit:
                too_big = AppError(
                    "payload_too_large",
                    "حجم درخواست بیش از حد مجاز است.",
                    status_code=413,
                )
                return _error_response(too_big)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    # ------------------------------------------------------------------
    # error handlers
    # ------------------------------------------------------------------
    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        return _error_response(exc)

    @app.exception_handler(RequestValidationError)
    async def handle_validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields = sorted({".".join(str(p) for p in e["loc"][1:]) for e in exc.errors() if e["loc"]})
        return _error_response(
            AppError(
                "invalid_request",
                "اطلاعات ارسال‌شده معتبر نیست.",
                hint="صفحه را دوباره بارگذاری کنید و اگر مشکل ادامه داشت متن فیلدها را کوتاه‌تر کنید.",
                status_code=422,
                fields=[f for f in fields if f][:10] or None,
            )
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http(request: Request, exc: StarletteHTTPException):
        if request.url.path.startswith("/api/"):
            return _error_response(
                AppError("not_found", "مسیر درخواست‌شده وجود ندارد.", status_code=exc.status_code)
            )
        return HTMLResponse("Not found", status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def handle_unexpected(_: Request, exc: Exception) -> JSONResponse:
        logger.error("Unhandled error: %s", type(exc).__name__)
        return _error_response(
            AppError(
                "internal_error",
                "خطای داخلی سرور رخ داد.",
                hint="دوباره تلاش کنید؛ اگر تکرار شد گزارش سرور را بررسی کنید.",
                status_code=500,
            )
        )

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def limit(request: Request, which: Literal["extract", "api"]) -> None:
        limiter = app.state.extract_limiter if which == "extract" else app.state.api_limiter
        wait = limiter.check(_client_key(request))
        if wait:
            seconds = int(wait) + 1
            raise AppError(
                "rate_limited",
                "تعداد درخواست‌ها بیش از حد مجاز است.",
                hint=f"حدود {seconds} ثانیه بعد دوباره تلاش کنید.",
                status_code=429,
                headers={"Retry-After": str(seconds)},
            )

    def check_item_count(draft: InvoiceDraft) -> None:
        if len(draft.items) > settings.max_items:
            raise AppError(
                "too_many_items",
                f"تعداد ردیف‌ها از {settings.max_items} بیشتر است.",
                hint="سند را در چند بخش پردازش کنید.",
                status_code=422,
            )

    def prepare_export(payload: ExportRequest) -> tuple[Invoice, ValidationReport]:
        check_item_count(payload.invoice)
        invoice, parse_issues = build_invoice(payload.invoice)
        invalid = [i.field for i in parse_issues if i.code == "value.invalid" and i.field]
        if invalid:
            raise ExportError(
                "invalid_values",
                "در برخی فیلدها مقدار عددی نامعتبر است.",
                hint="فیلدهای قرمزشده را اصلاح کنید و دوباره خروجی بگیرید.",
                fields=invalid,
            )
        if not invoice.items:
            raise ExportError(
                "no_items",
                "جدول اقلام خالی است.",
                hint="دست‌کم یک ردیف اضافه کنید.",
            )
        return invoice, validate_invoice(payload.invoice)

    # ------------------------------------------------------------------
    # pages and status
    # ------------------------------------------------------------------
    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def index(request: Request):
        return templates.TemplateResponse(request, "index.html", {"asset_v": APP_VERSION})

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/status", response_model=StatusResponse)
    async def status() -> StatusResponse:
        return StatusResponse(
            configured=settings.api_key_configured,
            model=settings.openrouter_model,
            max_upload_mb=settings.max_upload_mb,
            accepted_types=ACCEPTED_LABELS,
            max_items=settings.max_items,
            version=APP_VERSION,
        )

    # ------------------------------------------------------------------
    # extraction and validation
    # ------------------------------------------------------------------
    @app.post("/api/extract", response_model=ExtractResponse)
    async def extract(request: Request, file: UploadFile = File(...)) -> ExtractResponse:
        limit(request, "extract")
        if not settings.api_key_configured:
            raise api_key_missing()

        raw = await file.read(settings.max_upload_bytes + 1)
        prepared = await run_in_threadpool(
            prepare_image,
            raw,
            max_bytes=settings.max_upload_bytes,
            max_pixels=settings.max_image_pixels,
            min_side=settings.min_image_side,
            target_width=settings.image_target_width,
            max_side=settings.image_max_side,
        )

        slots: asyncio.Semaphore = app.state.extract_slots
        try:
            await asyncio.wait_for(slots.acquire(), timeout=0.05)
        except TimeoutError:
            raise AppError(
                "busy",
                "چند سند هم‌زمان در حال پردازش است.",
                hint="چند ثانیه بعد دوباره تلاش کنید.",
                status_code=429,
                headers={"Retry-After": "5"},
            ) from None
        try:
            draft = await extract_invoice(
                app.state.openrouter,
                prepared,
                max_items=settings.max_items,
                max_attempts=settings.extraction_max_attempts,
            )
        finally:
            slots.release()

        return ExtractResponse(
            invoice=draft, report=validate_invoice(draft), model=settings.openrouter_model
        )

    @app.post("/api/validate", response_model=ValidationReport)
    async def validate(request: Request, draft: InvoiceDraft) -> ValidationReport:
        limit(request, "api")
        check_item_count(draft)
        return validate_invoice(draft)

    # ------------------------------------------------------------------
    # exports
    # ------------------------------------------------------------------
    @app.post("/api/export/{kind}")
    async def export(
        kind: Literal["pdf", "csv", "moadian", "tsv"], request: Request, payload: ExportRequest
    ):
        limit(request, "api")
        invoice, report = prepare_export(payload)
        stem = exports.export_basename(invoice)

        if kind == "pdf":
            data = await run_in_threadpool(
                render_invoice_pdf, invoice, reviewed=payload.reviewed, issues=report.issues
            )
            return _download(data, "application/pdf", f"{stem}.pdf")
        if kind == "csv":
            return _download(exports.items_csv(invoice), "text/csv; charset=utf-8", f"{stem}.csv")
        if kind == "moadian":
            return _download(
                exports.moadian_helper_csv(invoice),
                "text/csv; charset=utf-8",
                f"{stem}-moadian-rial.csv",
            )
        text = exports.tsv_text(invoice)
        return Response(text, media_type="text/plain; charset=utf-8")

    return app


def _download(data: bytes, media_type: str, filename: str) -> Response:
    return Response(
        data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


configure_logging(get_settings().log_level)
app = create_app()
