import pytest
from hypothesis import given
from hypothesis import strategies as st

from reconcile.money import format_amount, parse_amount


@pytest.mark.parametrize(
    ("text", "currency", "expected"),
    [
        ("12.34", "USD", 1234),
        ("12.3", "USD", 1230),
        ("12", "USD", 1200),
        ("-0.05", "USD", -5),
        ("+7.00", "USD", 700),
        ("1,234,567.89", "USD", 123456789),
        ("500", "JPY", 500),
        ("1.234", "KWD", 1234),
        (" 12.34 ", "USD", 1234),
        ("12.340", "USD", 1234),
    ],
)
def test_parse(text: str, currency: str, expected: int) -> None:
    assert parse_amount(text, currency) == expected


@pytest.mark.parametrize(
    ("text", "currency"),
    [
        ("", "USD"),
        ("abc", "USD"),
        ("12.345", "USD"),  # a fraction of a cent: rounding it would invent a difference
        ("1.5", "JPY"),
        ("1.234,56", "USD"),  # European style, which could be misread by a factor of 1000
        ("12,34", "USD"),
        ("1e3", "USD"),
        ("NaN", "USD"),
        ("$12", "USD"),
    ],
)
def test_parse_refuses_what_it_could_misread(text: str, currency: str) -> None:
    with pytest.raises(ValueError, match="amount"):
        parse_amount(text, currency)


@given(st.integers(-(10**15) + 1, 10**15 - 1), st.sampled_from(["USD", "JPY", "KWD"]))
def test_what_is_formatted_reads_back_the_same(amount: int, currency: str) -> None:
    assert parse_amount(format_amount(amount, currency), currency) == amount


def test_format() -> None:
    assert format_amount(-123456, "USD") == "-1,234.56"
    assert format_amount(500, "JPY") == "500"
    assert format_amount(5, "KWD") == "0.005"


def test_very_large_amounts_are_refused() -> None:
    assert parse_amount("9" * 15, "USD") == int("9" * 15 + "00")
    with pytest.raises(ValueError, match="amount"):
        parse_amount("9" * 16, "USD")
