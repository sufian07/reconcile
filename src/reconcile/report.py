"""Puts a report into words, or into JSON."""

import re
from collections import Counter
from collections.abc import Iterator
from datetime import UTC, timedelta
from itertools import groupby
from operator import attrgetter

from reconcile.matching import Finding, Kind, Record, Report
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
        yield from (f"  {sentence(finding)}" for finding in findings[:limit])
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


def sentence(finding: Finding) -> str:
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


def parse_window(text: str) -> timedelta:
    match = re.fullmatch(r"([0-9]{1,6})([smhd])", text)
    if match is None:
        raise ValueError(f"{text[:40]!r} is not a time such as 30s, 15m, 6h or 2d")
    unit = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}[match[2]]
    return timedelta(**{unit: int(match[1])})
