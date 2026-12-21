"""Writes ours.csv and theirs.csv with a known number of planted faults.

    uv run python script/generate.py DIRECTORY [ROWS]

Prints the faults as JSON, to compare with `reconcile --json`.
"""

import csv
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from random import Random

FAULTS = ("missing", "duplicate", "amount", "currency", "timing", "probable")


def generate(directory: Path, rows: int, seed: int = 1) -> dict[str, int]:
    """Every thousandth payment or so gets a fault, cycling through all the kinds."""
    random = Random(seed)
    counts = dict.fromkeys((*FAULTS, "matched"), 0)
    ours: list[tuple[str, ...]] = []
    theirs: list[tuple[str, ...]] = []
    start = datetime(2026, 1, 1, tzinfo=UTC)
    for n in range(rows):
        # Each payment has its own minute, so a missing one never has a lookalike nearby.
        at = start + timedelta(minutes=n)
        cents = random.randint(100, 50_000)
        other, currency, later, key = cents, "USD", timedelta(seconds=random.randint(0, 50)), f"pay_{n}"
        fault = FAULTS[n // 1000 % len(FAULTS)] if n % 1000 == 500 else "matched"
        counts[fault] += 1
        match fault:
            case "amount":
                other -= random.randint(1, 99)
            case "currency":
                currency = "EUR"
            case "timing":
                later = timedelta(days=3)
            case "probable":
                key = ""
            case "duplicate":
                counts["matched"] += 1
                ours.append(
                    (f"o{n}b", f"pay_{n}", money(cents), "USD", (at + timedelta(seconds=5)).isoformat())
                )
        ours.append((f"o{n}", f"pay_{n}", money(cents), "USD", at.isoformat()))
        if fault != "missing":
            theirs.append((f"t{n}", key, money(other), currency, (at + later).isoformat()))
    random.shuffle(theirs)

    directory.mkdir(parents=True, exist_ok=True)
    for name, lines in (("ours.csv", ours), ("theirs.csv", theirs)):
        with open(directory / name, "w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(("id", "key", "amount", "currency", "at"))
            writer.writerows(lines)
    return counts


def money(cents: int) -> str:
    return f"{cents // 100}.{cents % 100:02}"


if __name__ == "__main__":
    print(json.dumps(generate(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 100_000)))
