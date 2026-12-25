"""Works out how to draw a report as a split tally stick.

Before paper accounts, a debt was cut into a stick as notches, wider ones for larger sums. The
stick was split along its length and each side kept a half. To settle, they put the halves together:
where the notches met, both sides agreed.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from reconcile.matching import Finding, Kind, Record, Report
from reconcile.money import format_amount

NOTCHES = 24  # on one stick
STICKS = 4  # in one report
WIDEST, NARROWEST = 44, 8  # a very small amount still has to be seen
HANDLE = 96  # bare wood on the left, where the name of each side goes
TIP = 28


@dataclass(frozen=True, slots=True)
class Cut:
    """One side of a notch. An absent one is drawn as the place where it should have been."""

    x: float
    width: float
    amount: str
    absent: bool


@dataclass(frozen=True, slots=True)
class Notch:
    finding: Finding
    middle: float
    ours: Cut
    theirs: Cut
    about: str


@dataclass(frozen=True, slots=True)
class Stick:
    width: float
    notches: list[Notch]
    total: int  # how many findings there are, drawn or not


def sticks(report: Report) -> dict[str, Stick]:
    """A stick for each of the first few currencies, with its notches in order of time.

    Matched findings come last in a report, so they are what a crowded stick leaves out first.
    """
    drawn: dict[str, list[Finding]] = {currency: [] for currency in list(report.totals)[:STICKS]}
    counts: Counter[str] = Counter()
    for finding in report.findings:
        for currency in {record.currency for record in (finding.ours, finding.theirs) if record}:
            counts[currency] += 1
            if currency in drawn and len(drawn[currency]) < NOTCHES:
                drawn[currency].append(finding)
    return {currency: _stick(found, currency, counts[currency]) for currency, found in drawn.items()}


def _stick(findings: list[Finding], currency: str, total: int) -> Stick:
    findings = sorted(findings, key=_time)
    pairs = [
        tuple(record if record and record.currency == currency else None for record in (f.ours, f.theirs))
        for f in findings
    ]
    records = [record for pair in pairs for record in pair if record]
    scale = _scale(records)
    longest = max(len(format_amount(record.amount, currency)) for record in records)
    step = max(66, 8 * longest + 14)
    notches = [
        _notch(finding, ours, theirs, HANDLE + step * (place + 0.5), scale)
        for place, (finding, (ours, theirs)) in enumerate(zip(findings, pairs, strict=True))
    ]
    return Stick(HANDLE + step * len(findings) + TIP, notches, total)


def alone(finding: Finding, middle: float) -> Notch:
    """A notch to look at by itself, where the larger of its two sums is the widest."""
    records = [record for record in (finding.ours, finding.theirs) if record]
    return _notch(finding, finding.ours, finding.theirs, middle, _scale(records))


def _notch(
    finding: Finding, ours: Record | None, theirs: Record | None, middle: float, scale: float
) -> Notch:
    """`ours` or `theirs` is left out if its currency has a stick of its own."""
    widths = [_width(record, scale) if record else 0 for record in (ours, theirs)]
    if finding.kind is Kind.CURRENCY and ours and theirs:
        widths = [WIDEST, WIDEST]  # sums in two currencies cannot be compared by width
    elif finding.kind is Kind.AMOUNT:
        wider = widths.index(max(widths))
        widths[wider] = max(widths[wider], widths[1 - wider] + 3)  # a cent has to be seen too
    # Both sides start at the same place, so that a wider one sticks out at one end only.
    left = middle - max(widths) / 2
    slip = 0
    if finding.kind is Kind.TIMING and ours and theirs:
        slip = 7 if ours.at < theirs.at else -7
    return Notch(
        finding,
        middle,
        _cut(ours, left - slip, widths[0] or widths[1]),
        _cut(theirs, left + slip, widths[1] or widths[0]),
        f"{_said(finding.ours)} in ours, {_said(finding.theirs)} in theirs: {finding.kind}",
    )


def _cut(record: Record | None, x: float, width: float) -> Cut:
    amount = format_amount(record.amount, record.currency) if record else ""
    return Cut(round(x, 1), round(width, 1), amount, absent=record is None)


def _scale(records: list[Record]) -> float:
    """Pixels for each cent, so that the largest amount gets the widest notch."""
    return WIDEST / max(1, *(abs(record.amount) for record in records))


def _width(record: Record, scale: float) -> float:
    return max(NARROWEST, abs(record.amount) * scale)


def _said(record: Record | None) -> str:
    return f"{format_amount(record.amount, record.currency)} {record.currency}" if record else "nothing"


def _time(finding: Finding) -> tuple[datetime, str]:
    record = finding.ours or finding.theirs
    assert record is not None
    return record.at, record.id
