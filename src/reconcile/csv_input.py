"""Reads records from CSV, and reports every bad row at once rather than the first."""

import csv
import re
from collections.abc import Iterable
from datetime import UTC, datetime

from reconcile.matching import Record
from reconcile.money import parse_amount

REQUIRED = ("id", "amount", "currency", "at")
SHOWN = 10


class CsvError(ValueError):
    """The file cannot be used. The message says why, with line numbers."""


def read_records(lines: Iterable[str], name: str) -> list[Record]:
    """Reads the columns id, amount, currency, at and, if there is one, key.

    They may be in any order, and other columns are ignored. A time without a zone
    is taken as UTC.
    """
    reader = csv.reader(lines, strict=True)
    records: list[Record] = []
    problems: list[str] = []
    try:
        header = next(reader, None)
        if not header:
            raise CsvError(f"{name}: the file is empty")
        columns = [column.strip().removeprefix("\ufeff").lower() for column in header]
        _check_columns(columns, name)
        for values in reader:
            if not values:
                continue  # a blank line
            try:
                if len(values) != len(columns):
                    raise ValueError(f"{len(values)} values for {len(columns)} columns")
                records.append(_record(dict(zip(columns, values, strict=True))))
            except ValueError as error:
                problems.append(f"line {reader.line_num}: {error}")
    except csv.Error as error:
        problems.append(f"line {reader.line_num}: {error}")
    except UnicodeDecodeError:
        raise CsvError(f"{name}: not a UTF-8 text file") from None

    if problems:
        more = [f"and {len(problems) - SHOWN} more"] if len(problems) > SHOWN else []
        raise CsvError("\n  ".join([f"{name}: some rows cannot be read", *problems[:SHOWN], *more]))
    return records


def _check_columns(columns: list[str], name: str) -> None:
    missing = [column for column in REQUIRED if column not in columns]
    if missing:
        raise CsvError(f"{name}: missing column {', '.join(missing)}")
    twice = [column for column in (*REQUIRED, "key") if columns.count(column) > 1]
    if twice:
        raise CsvError(f"{name}: more than one column named {', '.join(twice)}")


def _record(row: dict[str, str]) -> Record:
    id = row["id"].strip()
    if not id:
        raise ValueError("id is empty")
    currency = row["currency"].strip().upper()
    if not re.fullmatch("[A-Z]{3}", currency):
        raise ValueError(f"currency {row['currency'][:40]!r} is not a three-letter code")
    try:
        at = datetime.fromisoformat(row["at"].strip())
        at = at.astimezone(UTC) if at.tzinfo else at.replace(tzinfo=UTC)
    except (ValueError, OverflowError):
        raise ValueError(f"time {row['at'][:40]!r} is not like 2026-01-31T14:30:00Z") from None
    return Record(
        id=id,
        amount=parse_amount(row["amount"], currency),
        currency=currency,
        at=at,
        key=row.get("key", "").strip() or None,
    )
