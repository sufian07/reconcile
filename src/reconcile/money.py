"""Amounts as whole numbers of a currency's smallest unit, never as floats."""

import re

# Currencies that do not have two decimals, from ISO 4217. Any other code gets two.
_NO_DECIMALS = frozenset(("BIF", "CLP", "DJF", "GNF", "ISK", "JPY", "KMF", "KRW")) | frozenset(
    ("PYG", "RWF", "UGX", "VND", "VUV", "XAF", "XOF", "XPF")
)
_THREE_DECIMALS = frozenset(("BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"))

_LONGEST = 40  # characters of a bad value to repeat
_MOST_DIGITS = 15  # before the decimal point

_AMOUNT = re.compile(r"([+-]?)([0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.([0-9]+))?")


def decimals(currency: str) -> int:
    if currency in _NO_DECIMALS:
        return 0
    return 3 if currency in _THREE_DECIMALS else 2


def parse_amount(text: str, currency: str) -> int:
    """Reads "1,234.56" as 123456. Refuses anything it would have to guess at or round."""
    match = _AMOUNT.fullmatch(text.strip())
    if match is None:
        raise ValueError(f"amount {text[:_LONGEST]!r} is not a plain number such as 1234.56")
    sign, whole, fraction = match.groups(default="")
    whole = whole.replace(",", "")
    if len(whole.lstrip("0")) > _MOST_DIGITS:
        raise ValueError(f"amount {text[:_LONGEST]!r} is too large")
    places = decimals(currency)
    fraction = fraction.rstrip("0")
    if len(fraction) > places:
        raise ValueError(f"amount {text[:_LONGEST]!r} has more decimals than {currency} allows ({places})")
    amount = int(whole + fraction.ljust(places, "0"))
    return -amount if sign == "-" else amount


def format_amount(amount: int, currency: str) -> str:
    places = decimals(currency)
    whole, fraction = divmod(abs(amount), 10**places)
    text = f"{whole:,}" + (f".{fraction:0{places}}" if places else "")
    return f"-{text}" if amount < 0 else text
