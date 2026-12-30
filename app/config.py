"""Application settings, read from environment variables (and an optional .env file).

The OpenRouter key is only ever read on the server and is wrapped in
``SecretStr`` so it can not leak through ``repr()`` or logging by accident.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent
APP_VERSION = "2.0.0"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- OpenRouter -------------------------------------------------------
    openrouter_api_key: SecretStr | None = None
    openrouter_model: str = "google/gemini-2.5-flash"
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_timeout_seconds: float = Field(default=90.0, gt=0)
    openrouter_app_title: str = "AI Receipt & Invoice Review Desk"
    openrouter_referer: str | None = None
    openrouter_max_tokens: int = Field(default=4096, ge=256)

    # --- Uploads ------------------------------------------------------------
    max_upload_mb: int = Field(default=8, ge=1, le=50)
    max_image_pixels: int = Field(default=40_000_000, ge=1_000_000)
    min_image_side: int = Field(default=300, ge=50)
    image_target_width: int = Field(default=2000, ge=800)
    image_max_side: int = Field(default=4096, ge=1200)

    # --- Limits -------------------------------------------------------------
    max_items: int = Field(default=300, ge=1, le=2000)
    rate_limit_extract_per_minute: int = Field(default=8, ge=1)
    rate_limit_api_per_minute: int = Field(default=240, ge=1)
    max_concurrent_extractions: int = Field(default=3, ge=1)
    extraction_max_attempts: int = Field(default=2, ge=1, le=4)

    log_level: str = "INFO"

    @property
    def api_key_value(self) -> str | None:
        """The key as a plain string, or ``None`` when missing/blank/placeholder."""
        if self.openrouter_api_key is None:
            return None
        value = self.openrouter_api_key.get_secret_value().strip()
        if not value or "YOUR-KEY" in value.upper() or value.lower() == "changeme":
            return None
        return value

    @property
    def api_key_configured(self) -> bool:
        return self.api_key_value is not None

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
