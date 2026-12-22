"""Writes the paid Stripe Checkout sessions of a test-mode account as CSV, for reconcile.

    STRIPE_SECRET_KEY=sk_test_... uv run python script/stripe_export.py stripe.csv [--since 2026-12-01]

The key is the checkout session ID, the same one Ledgerline records. Live keys are refused:
this is for test data only.
"""

import argparse
import csv
import json
import os
import sys
import urllib.parse
import urllib.request
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from typing import Any

from reconcile.money import format_amount


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", help="the CSV file to write")
    parser.add_argument("--since", type=datetime.fromisoformat, help="only checkouts created from this time")
    parser.add_argument("--api", default="https://api.stripe.com", help=argparse.SUPPRESS)
    options = parser.parse_args(argv)

    key = os.environ.get("STRIPE_SECRET_KEY", "")
    if not key.startswith(("sk_test_", "rk_test_")):
        print("Set STRIPE_SECRET_KEY to a test-mode key (sk_test_ or rk_test_).", file=sys.stderr)
        return 2

    since = options.since and (options.since if options.since.tzinfo else options.since.replace(tzinfo=UTC))
    rows: list[tuple[str, str, str, str, str]] = [
        row(session) for session in sessions(options.api, key, since) if session["payment_status"] == "paid"
    ]
    rows.sort(key=lambda line: line[4])  # oldest first
    with open(options.out, "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(("id", "key", "amount", "currency", "at"))
        writer.writerows(rows)
    print(f"{len(rows)} paid checkouts written to {options.out}", file=sys.stderr)
    return 0


def sessions(api: str, key: str, since: datetime | None) -> Iterator[dict[str, Any]]:
    """Every completed checkout session, a page at a time."""
    query: dict[str, str] = {"status": "complete", "limit": "100"}
    if since:
        query["created[gte]"] = str(int(since.timestamp()))
    while True:
        url = f"{api}/v1/checkout/sessions?{urllib.parse.urlencode(query)}"
        request = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}"})
        with urllib.request.urlopen(request, timeout=30) as response:
            page = json.load(response)
        yield from page["data"]
        if not page["has_more"] or not page["data"]:
            return
        query["starting_after"] = page["data"][-1]["id"]


def row(session: dict[str, Any]) -> tuple[str, str, str, str, str]:
    currency = str(session["currency"]).upper()
    return (
        session.get("payment_intent") or session["id"],
        session["id"],
        format_amount(int(session["amount_total"]), currency),
        currency,
        datetime.fromtimestamp(session["created"], UTC).isoformat(),
    )


if __name__ == "__main__":
    sys.exit(main())
