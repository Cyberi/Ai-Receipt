"""Thin async client for OpenRouter's chat-completions endpoint.

Only this module talks to the network. It maps every failure to an
:class:`ExtractionError` with a Persian message; the upstream response body is
logged at DEBUG level only (never forwarded to the browser) and the API key is
never part of any message.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx

from app.config import Settings
from app.errors import ExtractionError, api_key_missing

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Completion:
    text: str
    finish_reason: str | None = None


def _status_error(status: int) -> ExtractionError:
    if status in (401, 403):
        return ExtractionError(
            "upstream_auth",
            "سرویس OpenRouter کلید را نپذیرفت.",
            hint="کلید را در پنل OpenRouter بررسی یا جایگزین کنید و سرور را دوباره اجرا کنید.",
            status_code=502,
        )
    if status == 402:
        return ExtractionError(
            "upstream_credit",
            "اعتبار حساب OpenRouter کافی نیست.",
            hint="حساب را شارژ کنید یا مدل دیگری انتخاب کنید.",
            status_code=502,
        )
    if status in (400, 404):
        return ExtractionError(
            "upstream_model",
            "مدل انتخاب‌شده در دسترس نیست یا تصویر را نمی‌پذیرد.",
            hint="مقدار OPENROUTER_MODEL را بررسی کنید؛ مدل باید ورودی تصویر را پشتیبانی کند.",
            status_code=502,
        )
    if status == 408:
        return ExtractionError(
            "upstream_timeout",
            "پاسخ سرویس بیش از حد طول کشید.",
            hint="دوباره تلاش کنید.",
            status_code=504,
            retryable=True,
        )
    if status == 429:
        return ExtractionError(
            "upstream_rate_limit",
            "سرویس موقتاً درخواست‌ها را محدود کرده است.",
            hint="چند لحظه بعد دوباره تلاش کنید.",
            status_code=429,
        )
    return ExtractionError(
        "upstream_unavailable",
        "سرویس OpenRouter پاسخ معتبری نداد.",
        hint="چند لحظه بعد دوباره تلاش کنید.",
        status_code=502,
        retryable=status >= 500,
    )


def _text_from_message(message: object) -> str | None:
    if not isinstance(message, dict):
        return None
    content = message.get("content")
    if isinstance(content, str) and content.strip():
        return content
    if isinstance(content, list):
        parts = [
            p["text"]
            for p in content
            if isinstance(p, dict)
            and p.get("type") in (None, "text")
            and isinstance(p.get("text"), str)
        ]
        joined = "".join(parts)
        if joined.strip():
            return joined
    return None


class OpenRouterClient:
    def __init__(self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None):
        self._settings = settings
        self._transport = transport

    @property
    def model(self) -> str:
        return self._settings.openrouter_model

    async def complete(self, *, prompt: str, image_data_url: str) -> Completion:
        key = self._settings.api_key_value
        if key is None:
            raise api_key_missing()

        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "X-Title": self._settings.openrouter_app_title,
        }
        if self._settings.openrouter_referer:
            headers["HTTP-Referer"] = self._settings.openrouter_referer

        payload = {
            "model": self._settings.openrouter_model,
            "max_tokens": self._settings.openrouter_max_tokens,
            "temperature": 0,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": image_data_url}},
                    ],
                }
            ],
        }
        url = self._settings.openrouter_base_url.rstrip("/") + "/chat/completions"
        timeout = httpx.Timeout(self._settings.openrouter_timeout_seconds, connect=15.0)

        try:
            async with httpx.AsyncClient(timeout=timeout, transport=self._transport) as client:
                response = await client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise ExtractionError(
                "upstream_timeout",
                "پاسخ سرویس بیش از حد طول کشید.",
                hint="دوباره تلاش کنید؛ اگر تکرار شد تصویر کوچک‌تری بفرستید.",
                status_code=504,
                retryable=True,
            ) from exc
        except httpx.HTTPError as exc:
            logger.warning("OpenRouter request failed: %s", type(exc).__name__)
            raise ExtractionError(
                "upstream_network",
                "اتصال به سرویس OpenRouter برقرار نشد.",
                hint="اتصال اینترنت سرور را بررسی کنید و دوباره تلاش کنید.",
                status_code=502,
                retryable=True,
            ) from exc

        if response.status_code != 200:
            logger.warning("OpenRouter returned HTTP %s", response.status_code)
            logger.debug("OpenRouter error body: %.300s", response.text)
            raise _status_error(response.status_code)

        try:
            data = response.json()
        except ValueError as exc:
            raise _bad_output("پاسخ سرویس JSON معتبر نبود.") from exc
        if not isinstance(data, dict):
            raise _bad_output("ساختار پاسخ سرویس نامعتبر بود.")
        if isinstance(data.get("error"), dict):
            code = data["error"].get("code")
            if isinstance(code, int) and code != 200:
                raise _status_error(code)
            raise _bad_output("سرویس خطا برگرداند.")

        choices = data.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise _bad_output("پاسخ سرویس خالی بود.")
        choice = choices[0]
        text = _text_from_message(choice.get("message"))
        finish = choice.get("finish_reason")
        if text is None:
            raise _bad_output("مدل خروجی تولید نکرد.", retryable=True)
        return Completion(text=text, finish_reason=finish if isinstance(finish, str) else None)


def _bad_output(detail: str, *, retryable: bool = False) -> ExtractionError:
    logger.warning("Unusable model output: %s", detail)
    return ExtractionError(
        "bad_model_output",
        "پاسخ مدل قابل خواندن نبود.",
        hint="دوباره تلاش کنید یا تصویر واضح‌تری بفرستید.",
        status_code=502,
        retryable=retryable,
    )
