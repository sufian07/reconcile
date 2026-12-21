"""The one page: a form, and a report or an error when there is one."""

from collections import Counter
from itertools import groupby
from operator import attrgetter

from jinja2 import Environment, PackageLoader, StrictUndefined

from reconcile.matching import Finding, Kind, Record, Report
from reconcile.money import format_amount
from reconcile.report import EXPLANATION, HEADING
from reconcile.web.limits import size

ROWS_PER_KIND = 100
WINDOWS = {"1m": "1 minute", "1h": "1 hour", "6h": "6 hours", "1d": "1 day", "3d": "3 days", "7d": "7 days"}

_templates = Environment(
    loader=PackageLoader("reconcile.web", "."),
    autoescape=True,
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
)


def render(
    max_bytes: int,
    *,
    report: Report | None = None,
    window: str = "1d",
    error: str | None = None,
    example: bool = False,
) -> str:
    return _templates.get_template("page.html").render(
        limit=size(max_bytes),
        windows=WINDOWS,
        window=window,
        error=error,
        example=example,
        report=_view(report) if report else None,
    )


def _view(report: Report) -> dict[str, object]:
    counts = Counter(finding.kind for finding in report.findings)
    sections = []
    for kind, group in groupby(report.findings, attrgetter("kind")):
        if kind is not Kind.MATCHED:
            findings = list(group)
            sections.append(
                {
                    "heading": HEADING[kind],
                    "count": f"{len(findings):,}",
                    "rows": [_row(finding) for finding in findings[:ROWS_PER_KIND]],
                    "more": f"{len(findings) - ROWS_PER_KIND:,}" if len(findings) > ROWS_PER_KIND else None,
                }
            )
    return {
        "clean": report.clean,
        "matched": f"{counts[Kind.MATCHED]:,}",
        "unmatched": f"{len(report.findings) - counts[Kind.MATCHED]:,}",
        "sections": sections,
        "totals": [
            {
                "currency": currency,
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


def _row(finding: Finding) -> dict[str, object]:
    ours, theirs = finding.ours, finding.theirs
    key = (ours and ours.key) or (theirs and theirs.key)
    return {"key": key or "none", "ours": _cell(ours), "theirs": _cell(theirs)}


def _cell(record: Record | None) -> dict[str, str] | None:
    if record is None:
        return None
    return {
        "id": record.id,
        "amount": f"{format_amount(record.amount, record.currency)} {record.currency}",
        "at": f"{record.at:%Y-%m-%d %H:%M:%S}",
    }
