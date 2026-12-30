"""Application errors with user-facing Persian messages.

Every error carries a stable ``code`` (for the UI and tests), a short message
saying what happened, and an optional hint saying what the user can do.
Upstream response bodies are never forwarded to the browser.
"""

from __future__ import annotations


class AppError(Exception):
    status_code = 400

    def __init__(
        self,
        code: str,
        message: str,
        *,
        hint: str | None = None,
        status_code: int | None = None,
        fields: list[str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint
        self.fields = fields
        self.headers = headers
        if status_code is not None:
            self.status_code = status_code


class ImageError(AppError):
    status_code = 422


class ExtractionError(AppError):
    """The model service failed or returned something unusable."""

    status_code = 502

    def __init__(self, *args: object, retryable: bool = False, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self.retryable = retryable


class ExportError(AppError):
    status_code = 422


def api_key_missing() -> AppError:
    return AppError(
        "api_key_missing",
        "کلید OpenRouter روی سرور تنظیم نشده است.",
        hint="مقدار OPENROUTER_API_KEY را در فایل .env قرار دهید و سرور را دوباره اجرا کنید.",
        status_code=503,
    )
