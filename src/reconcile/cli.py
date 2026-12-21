"""The command. Exits with 0 if both files agree, 1 if they differ, 2 if it could not tell."""

import argparse
import io
import json
import re
import sys
from collections import Counter
from collections.abc import Iterator, Sequence
from datetime import UTC, timedelta
from itertools import groupby
from operator import attrgetter

from reconcile.csv_input import read_records
from reconcile.matching import Finding, Kind, Record, Report, reconcile
from reconcile.money import format_amount

EXPLANATION = {
    Kind.MISSING: "rows only one side has",
    Kind.DUPLICATE: "duplicates",
    Kind.AMOUNT: "amounts that differ",
    Kind.CURRENCY: "currencies that differ",
}

HEADING = {
    Kind.MISSING: "Only on one side",
    Kind.DUPLICATE: "Duplicates",
    Kind.AMOUNT: "Different amounts",
    Kind.CURRENCY: "Different currencies",
    Kind.TIMING: "Too far apart in time",
    Kind.PROBABLE: "Probably the same, but without a shared key",
}


def main(argv: Sequence[str] | None = None) -> int:
    options = _parser().parse_args(argv)
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="backslashreplace")  # an old console must not stop the report
    try:
        ours, theirs = _read(options.ours), _read(options.theirs)
        report = reconcile(ours, theirs, window=options.window)
    except OSError as error:
        print(f"{error.filename}: {error.strerror}", file=sys.stderr)
        return 2
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2

    if options.json:
        print(json.dumps(as_json(report), indent=2))
    else:
        print("\n".join(as_text(report, options.limit)))
    return 0 if report.clean else 1


def as_text(report: Report, limit: int) -> Iterator[str]:
    counts = Counter(finding.kind for finding in report.findings)
    if report.clean:
        yield f"Everything matches: {counts[Kind.MATCHED]:,} matched."
    else:
        yield ", ".join(f"{counts[kind]:,} {kind}" for kind in reversed(Kind) if counts[kind])

    for currency, total in report.totals.items():
        ours, theirs, difference = (
            format_amount(amount, currency) for amount in (total.ours, total.theirs, total.difference)
        )
        yield f"\n{currency}: ours {ours}, theirs {theirs}, difference {difference}"
        for kind, amount in total.explained_by.items():
            yield f"  {format_amount(amount, currency)} from {EXPLANATION[kind]}"

    for kind, group in groupby(report.findings, attrgetter("kind")):
        if kind is Kind.MATCHED:
            continue
        findings = list(group)
        yield f"\n{HEADING[kind]}"
        yield from (f"  {_sentence(finding)}" for finding in findings[:limit])
        if len(findings) > limit:
            yield f"  and {len(findings) - limit:,} more"


def as_json(report: Report) -> dict[str, object]:
    counts = Counter(finding.kind for finding in report.findings)
    return {
        "clean": report.clean,
        "counts": {kind: counts[kind] for kind in Kind},
        "totals": {
            currency: {
                "ours": format_amount(total.ours, currency),
                "theirs": format_amount(total.theirs, currency),
                "difference": format_amount(total.difference, currency),
                "explained_by": {k: format_amount(v, currency) for k, v in total.explained_by.items()},
            }
            for currency, total in report.totals.items()
        },
        "findings": [
            {"kind": f.kind, "ours": _record_json(f.ours), "theirs": _record_json(f.theirs)}
            for f in report.findings
            if f.kind is not Kind.MATCHED
        ],
    }


def _record_json(record: Record | None) -> dict[str, str | None] | None:
    if record is None:
        return None
    return {
        "id": record.id,
        "key": record.key,
        "amount": format_amount(record.amount, record.currency),
        "currency": record.currency,
        "at": record.at.isoformat(),
    }


def _sentence(finding: Finding) -> str:
    ours, theirs = finding.ours, finding.theirs
    if ours and theirs:
        name = f"{ours.id} and {theirs.id}" + (
            f" ({ours.key})" if ours.key and ours.key == theirs.key else ""
        )
        if finding.kind in (Kind.AMOUNT, Kind.CURRENCY):
            return f"{name}: {_money(ours)} in ours, {_money(theirs)} in theirs"
        return f"{name}: {_money(ours)}, {_time(ours)} in ours, {_time(theirs)} in theirs"
    side, record = ("ours", ours) if ours else ("theirs", theirs)
    assert record is not None
    name = record.id + (f" ({record.key})" if record.key else "")
    what = "is only in" if finding.kind is Kind.MISSING else "is an extra copy in"
    return f"{name}: {_money(record)} {what} {side}, {_time(record)}"


def _money(record: Record) -> str:
    return f"{format_amount(record.amount, record.currency)} {record.currency}"


def _time(record: Record) -> str:
    return record.at.astimezone(UTC).strftime("%Y-%m-%d %H:%M")


def _read(path: str) -> list[Record]:
    with open(path, encoding="utf-8", newline="") as file:
        return read_records(file, path)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reconcile",
        description="Compares two CSV files of payments and explains every difference.",
        epilog="Exits with 0 if they agree, 1 if they differ, and 2 if a file cannot be used.",
    )
    parser.add_argument("ours", help="your own records")
    parser.add_argument("theirs", help="the other side's, such as the payment provider's")
    parser.add_argument(
        "--window",
        type=_window,
        default=timedelta(days=1),
        metavar="TIME",
        help="how far apart two times may be, such as 30s, 15m, 6h or 2d (default: 1d)",
    )
    parser.add_argument(
        "--limit", type=_limit, default=20, metavar="N", help="findings to list of each kind (default: 20)"
    )
    parser.add_argument("--json", action="store_true", help="write the whole report as JSON")
    return parser


def _window(text: str) -> timedelta:
    match = re.fullmatch(r"([0-9]{1,6})([smhd])", text)
    if match is None:
        raise argparse.ArgumentTypeError(f"{text!r} is not a time such as 30s, 15m, 6h or 2d")
    unit = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}[match[2]]
    return timedelta(**{unit: int(match[1])})


def _limit(text: str) -> int:
    if not re.fullmatch("[0-9]{1,9}", text):
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number")
    return int(text)
