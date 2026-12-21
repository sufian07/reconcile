"""The command. Exits with 0 if both files agree, 1 if they differ, 2 if it could not tell."""

import argparse
import io
import json
import re
import sys
from collections.abc import Sequence
from datetime import timedelta

from reconcile.csv_input import read_records
from reconcile.matching import Record, reconcile
from reconcile.report import as_json, as_text, parse_window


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
    try:
        return parse_window(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def _limit(text: str) -> int:
    if not re.fullmatch("[0-9]{1,9}", text):
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number")
    return int(text)
