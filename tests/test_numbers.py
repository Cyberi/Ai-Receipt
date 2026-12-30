from decimal import Decimal

import pytest

from app.utils.numbers import (
    InvalidNumberError,
    dec_str,
    format_amount,
    normalize_digits,
    parse_decimal,
    round_money,
)


def test_normalize_persian_and_arabic_digits():
    assert normalize_digits("۱۲۳۴۵۶۷۸۹۰") == "1234567890"
    assert normalize_digits("٠١٢٣٤٥٦٧٨٩") == "0123456789"
    assert normalize_digits("INV-۲۰۲۴-٠٠١٢") == "INV-2024-0012"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1250000", "1250000"),
        ("۱,۲۵۰,۰۰۰", "1250000"),
        ("۱٬۲۵۰٬۰۰۰", "1250000"),
        ("١،٢٥٠،٠٠٠", "1250000"),
        ("1 250 000", "1250000"),
        ("1\u00a0250\u00a0000", "1250000"),
        ("۲/۵", "2.5"),
        ("۲٫۵", "2.5"),
        ("1,250,000.50", "1250000.50"),
        ("-500", "-500"),
        ("\u2212500", "-500"),
        ("0", "0"),
        (1250000, "1250000"),
        (12.5, "12.5"),
        (Decimal("7.10"), "7.10"),
    ],
)
def test_parse_decimal_accepts(raw, expected):
    assert parse_decimal(raw) == Decimal(expected)


@pytest.mark.parametrize("raw", [None, "", "   ", "\u200c"])
def test_empty_is_unknown_not_zero(raw):
    assert parse_decimal(raw) is None


@pytest.mark.parametrize(
    "raw",
    [
        "abc",
        "12a",
        "1,25",
        "1,2500",
        "1/2/3",
        "1/2.5",
        "1e5",
        "NaN",
        "inf",
        "--5",
        "1.2.3",
        "۱۲ریال",
        True,
    ],
)
def test_parse_decimal_rejects_instead_of_guessing(raw):
    with pytest.raises(InvalidNumberError):
        parse_decimal(raw)


def test_float_special_values_rejected():
    for bad in (float("nan"), float("inf")):
        with pytest.raises(InvalidNumberError):
            parse_decimal(bad)


def test_percent_only_when_allowed():
    assert parse_decimal("۹٪", allow_percent=True) == Decimal(9)
    assert parse_decimal("9%", allow_percent=True) == Decimal(9)
    with pytest.raises(InvalidNumberError):
        parse_decimal("9%")


def test_dec_str_has_no_exponent_or_trailing_zeros():
    assert dec_str(Decimal("1250000")) == "1250000"
    assert dec_str(Decimal("1.2500")) == "1.25"
    assert dec_str(Decimal("-0")) == "0"
    assert dec_str(Decimal("1E+3")) == "1000"
    assert dec_str(None) is None


def test_round_money_is_half_up():
    assert round_money(Decimal("2.5")) == Decimal(3)
    assert round_money(Decimal("3.5")) == Decimal(4)
    assert round_money(Decimal("-2.5")) == Decimal(-3)
    assert round_money(Decimal("2.4999")) == Decimal(2)


def test_format_amount():
    assert format_amount(Decimal("1250000")) == "1,250,000"
    assert format_amount(Decimal("-1250000.5")) == "-1,250,000.5"
    assert format_amount(None) == ""
