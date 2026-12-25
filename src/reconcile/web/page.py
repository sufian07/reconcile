"""The one page: a form, and a report or an error when there is one."""

from collections import Counter
from datetime import timedelta
from itertools import groupby
from operator import attrgetter

from jinja2 import Environment, PackageLoader, StrictUndefined

from reconcile.matching import Finding, Kind, Record, Report
from reconcile.money import format_amount
from reconcile.report import EXPLANATION, HEADING
from reconcile.web.limits import size
from reconcile.web.tally import alone, sticks

ROWS_PER_KIND = 100
WINDOWS = {"1m": "1 minute", "1h": "1 hour", "6h": "6 hours", "1d": "1 day", "3d": "3 days", "7d": "7 days"}

MEANING = {
    Kind.MISSING: "The other side has no payment that could be this one.",
    Kind.DUPLICATE: "The same key appears again after its payment was already accounted for.",
    Kind.AMOUNT: "Both sides know the payment, but not for the same sum.",
    Kind.CURRENCY: "Both sides know the payment, but in different currencies.",
    Kind.TIMING: "Same key and same amount, but further apart than you allowed.",
    Kind.PROBABLE: "Same amount at about the same time. That is a guess, so check it.",
}

_templates = Environment(
    loader=PackageLoader("reconcile.web", "."),
    autoescape=True,
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
)
_templates.filters["id"] = id


def render(
    max_bytes: int,
    *,
    report: Report | None = None,
    window: str = "1d",
    error: str | None = None,
    example: bool = False,
    front: bool = False,
) -> str:
    """`front` shows only the stick of the report, above the form."""
    return _templates.get_template("page.html").render(
        limit=size(max_bytes),
        windows=WINDOWS,
        window=window,
        error=error,
        example=example,
        front=front,
        report=_view(report) if report else None,
    )


def _view(report: Report) -> dict[str, object]:
    counts = Counter(finding.kind for finding in report.findings)
    sections = []
    places: dict[int, str] = {}  # where on the page each finding is
    for kind, group in groupby(report.findings, attrgetter("kind")):
        if kind is not Kind.MATCHED:
            findings = list(group)
            shown = findings[:ROWS_PER_KIND]
            places |= {id(finding): f"{kind}-{number}" for number, finding in enumerate(shown, 1)}
            sections.append(
                {
                    "kind": kind,
                    "heading": HEADING[kind],
                    "meaning": MEANING[kind],
                    "nothing": "no extra copy" if kind is Kind.DUPLICATE else "not there",
                    "count": f"{len(findings):,}",
                    "rows": [_row(finding, places[id(finding)]) for finding in shown],
                    "more": f"{len(findings) - ROWS_PER_KIND:,}" if len(findings) > ROWS_PER_KIND else None,
                }
            )
    drawn = sticks(report)
    return {
        "clean": report.clean,
        "matched": f"{counts[Kind.MATCHED]:,}",
        "unmatched": f"{len(report.findings) - counts[Kind.MATCHED]:,}",
        "sections": sections,
        "places": places,
        "totals": [
            {
                "currency": currency,
                "stick": drawn.get(currency),
                "ours": format_amount(total.ours, currency),
                "theirs": format_amount(total.theirs, currency),
                "difference": format_amount(total.difference, currency),
                "reasons": [
                    (format_amount(amount, currency), EXPLANATION[kind])
                    for kind, amount in total.explained_by.items()
                ],
            }
            for currency, total in report.totals.items()
        ],
    }


def _row(finding: Finding, place: str) -> dict[str, object]:
    return {
        "place": place,
        "notch": alone(finding, 32),
        "note": _note(finding),
        "ours": _cell(finding.ours),
        "theirs": _cell(finding.theirs),
    }


def _note(finding: Finding) -> str | None:
    """What a person would otherwise have to work out from the two sides."""
    ours, theirs = finding.ours, finding.theirs
    if not ours or not theirs:
        return None
    if finding.kind is Kind.AMOUNT:
        more = ours.amount - theirs.amount
        side = "ours" if more > 0 else "theirs"
        return f"{format_amount(abs(more), ours.currency)} more in {side}"
    if finding.kind is Kind.TIMING:
        return f"{_span(abs(ours.at - theirs.at))} apart"
    return None


def _span(time: timedelta) -> str:
    """The two largest units, such as "2 days 15 h"."""
    hours, seconds = divmod(time.seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    units = [
        (time.days, "day" if time.days == 1 else "days"),
        (hours, "h"),
        (minutes, "min"),
        (seconds, "s"),
    ]
    while len(units) > 1 and not units[0][0]:
        units.pop(0)
    return " ".join(f"{count:,} {unit}" for count, unit in units[:2] if count) or "less than 1 s"


def _cell(record: Record | None) -> dict[str, str | None] | None:
    if record is None:
        return None
    return {
        "id": record.id,
        "key": record.key,
        "amount": f"{format_amount(record.amount, record.currency)} {record.currency}",
        "at": f"{record.at:%Y-%m-%d %H:%M:%S}",
    }
