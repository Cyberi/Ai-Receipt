import logging
import pathlib
import re

from app.logging_setup import RedactSecretsFilter
from app.utils.ratelimit import SlidingWindowLimiter

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_rate_limiter_window():
    now = [0.0]
    limiter = SlidingWindowLimiter(2, 60, clock=lambda: now[0])
    assert limiter.check("a") == 0 and limiter.check("a") == 0
    assert limiter.check("a") > 0
    assert limiter.check("b") == 0  # separate client
    now[0] = 61
    assert limiter.check("a") == 0


def test_log_filter_redacts_keys():
    record = logging.LogRecord(
        "x", logging.INFO, "f", 1, "key=%s", ("sk-or-v1-abcdef1234567890",), None
    )
    RedactSecretsFilter().filter(record)
    assert "abcdef" not in record.getMessage() and "[REDACTED]" in record.getMessage()


def test_repository_contains_no_real_looking_api_keys():
    pattern = re.compile(r"sk-or-v1-[0-9a-f]{20,}")
    offenders = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or any(
            p in {".git", ".venv", "__pycache__", "node_modules", ".pytest_cache"}
            for p in path.parts
        ):
            continue
        if path.suffix in {".png", ".woff2", ".ttf", ".pdf", ".jpg", ".zip"}:
            continue
        if pattern.search(path.read_text(encoding="utf-8", errors="ignore")):
            offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []


def test_env_file_is_ignored_by_git():
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".env" in ignore and "!.env.example" in ignore
