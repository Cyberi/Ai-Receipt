"""Number parsing and formatting helpers.

All money arithmetic in the project goes through ``Decimal``. The parser is
deliberately strict: an unreadable value raises :class:`InvalidNumberError`
instead of being guessed, and an *empty* value is ``None`` — never ``0``.
"""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

_PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
_ARABIC_DIGITS = "٠١٢٣٤٥٦٧٨٩"
_DIGIT_MAP = {ord(c): str(i) for i, c in enumerate(_PERSIAN_DIGITS)}
_DIGIT_MAP.update({ord(c): str(i) for i, c in enumerate(_ARABIC_DIGITS)})

_NOISE_RE = re.compile(r"[\s\u00a0\u2009\u202f\u200c\u200d\u200e\u200f]+")
_PLAIN_RE = re.compile(r"^[+-]?\d{1,18}(?:\.\d{1,6})?$")
_GROUPED_RE = re.compile(r"^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d{1,6})?$")

_ONE = Decimal(1)


class InvalidNumberError(ValueError):
    """Raised when text can not be read as a number without guessing."""


def normalize_digits(text: str) -> str:
    """Replace Persian and Arabic-Indic digits with ASCII digits."""
    return text.translate(_DIGIT_MAP)


def parse_decimal(value: object, *, allow_percent: bool = False) -> Decimal | None:
    """Parse ``value`` into a ``Decimal``.

    * ``None`` / blank text -> ``None`` (unknown, *not* zero)
    * Persian/Arabic digits, ``٬ ، ,`` as thousands separators, ``٫ /`` as the
      decimal separator are understood.
    * Anything else raises :class:`InvalidNumberError`.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        raise InvalidNumberError("boolean is not a number")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise InvalidNumberError("not finite")
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise InvalidNumberError("not finite")
        return Decimal(repr(value))
    if not isinstance(value, str):
        raise InvalidNumberError("unsupported type")

    text = _NOISE_RE.sub("", value)
    if not text:
        return None
    text = normalize_digits(text)
    text = text.replace("\u2212", "-").replace("\u2013", "-")
    text = text.replace("\u066b", ".").replace("\u066c", ",").replace("\u060c", ",")
    if allow_percent:
        text = text.rstrip("%\u066a")
    if "/" in text:
        if text.count("/") != 1 or "." in text:
            raise InvalidNumberError("ambiguous separator")
        text = text.replace("/", ".")

    if _PLAIN_RE.match(text):
        pass
    elif _GROUPED_RE.match(text):
        text = text.replace(",", "")
    else:
        raise InvalidNumberError("unreadable number")
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise InvalidNumberError("unreadable number") from exc


def dec_str(value: Decimal | None) -> str | None:
    """Plain (no exponent, no trailing zeros) string form of a Decimal."""
    if value is None:
        return None
    text = format(value.normalize(), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def round_money(value: Decimal) -> Decimal:
    """Round to a whole currency unit, halves away from zero (explicit rule)."""
    return value.quantize(_ONE, rounding=ROUND_HALF_UP)


def format_amount(value: Decimal | None) -> str:
    """Human readable amount with thousands separators, e.g. ``1,250,000``."""
    text = dec_str(value)
    if text is None:
        return ""
    sign = ""
    if text.startswith("-"):
        sign, text = "-", text[1:]
    whole, _, frac = text.partition(".")
    grouped = f"{int(whole):,}"
    return f"{sign}{grouped}{'.' + frac if frac else ''}"
