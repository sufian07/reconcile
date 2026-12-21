"""Matches two sets of records and names every difference.

Works in two passes. Records that share a key are compared first, because a key is
evidence. What is left on both sides is then paired by amount and time, which is only
a guess, and is reported as one.

The result does not depend on the order of the input: ties are broken by time and ID.
"""

from collections import defaultdict
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from functools import cached_property
from operator import attrgetter


class Kind(StrEnum):
    """What was found. Listed in the order a person should look at them."""

    MISSING = "missing"  # only one side has it
    DUPLICATE = "duplicate"  # an extra copy of a key that is already accounted for
    AMOUNT = "amount"  # same key, different amount
    CURRENCY = "currency"  # same key, different currency
    TIMING = "timing"  # same key and amount, but further apart than the window
    PROBABLE = "probable"  # no shared key, but the same amount within the window
    MATCHED = "matched"


PRIORITY = {kind: position for position, kind in enumerate(Kind)}


@dataclass(frozen=True, slots=True)
class Record:
    """One movement of money. Amounts are in the currency's smallest unit, such as cents."""

    id: str
    amount: int
    currency: str
    at: datetime
    key: str | None = None  # what both sides call this payment, if they share a name for it

    def __post_init__(self) -> None:
        if self.at.tzinfo is None:
            raise ValueError(f"record {self.id}: the time needs a time zone")


@dataclass(frozen=True, slots=True)
class Finding:
    kind: Kind
    ours: Record | None = None
    theirs: Record | None = None


@dataclass(slots=True)
class Total:
    """One currency's sums, and which kinds of finding make up the difference."""

    ours: int = 0
    theirs: int = 0
    explained_by: dict[Kind, int] = field(default_factory=dict)

    @property
    def difference(self) -> int:
        return self.ours - self.theirs


@dataclass(frozen=True)
class Report:
    findings: tuple[Finding, ...]

    @property
    def clean(self) -> bool:
        """Whether both sides agree completely. A probable match is not agreement."""
        return all(finding.kind is Kind.MATCHED for finding in self.findings)

    @cached_property
    def totals(self) -> dict[str, Total]:
        """Sums by currency. Every record is in exactly one finding, so what the
        findings explain always adds up to the whole difference."""
        totals: defaultdict[str, Total] = defaultdict(Total)
        for finding in self.findings:
            for record, sign in ((finding.ours, 1), (finding.theirs, -1)):
                if record is None:
                    continue
                total = totals[record.currency]
                if sign > 0:
                    total.ours += record.amount
                else:
                    total.theirs += record.amount
                total.explained_by[finding.kind] = (
                    total.explained_by.get(finding.kind, 0) + sign * record.amount
                )
        for total in totals.values():
            total.explained_by = {kind: amount for kind, amount in total.explained_by.items() if amount}
        return dict(sorted(totals.items()))


def reconcile(ours: Iterable[Record], theirs: Iterable[Record], *, window: timedelta) -> Report:
    """Compares two sets of records. Times up to `window` apart count as the same."""
    if window < timedelta():
        raise ValueError("the window cannot be negative")
    our_groups = _group(_in_order(ours, "ours"), attrgetter("key"))
    their_groups = _group(_in_order(theirs, "theirs"), attrgetter("key"))

    findings: list[Finding] = []
    ours_left = our_groups.pop(None, [])
    theirs_left = their_groups.pop(None, [])
    for key in our_groups.keys() | their_groups.keys():
        group = _compare_same_key(our_groups.get(key, []), their_groups.get(key, []), window)
        for finding in group:
            # Set aside, in case the other side has it under another key. Duplicates are
            # not: pairing one with a lookalike would hide a double booking.
            if finding.kind is not Kind.MISSING:
                findings.append(finding)
            elif finding.ours:
                ours_left.append(finding.ours)
            elif finding.theirs:
                theirs_left.append(finding.theirs)

    findings += _compare_leftovers(ours_left, theirs_left, window)
    return Report(tuple(sorted(findings, key=_reading_order)))


def _compare_same_key(ours: list[Record], theirs: list[Record], window: timedelta) -> list[Finding]:
    """Compares the records of one key, usually one on each side.

    When there are several, the best pairs are taken first, so that an extra copy
    shows up as a duplicate rather than as a wrong amount.
    """
    if len(ours) == len(theirs) == 1:
        return [_compare_pair(ours[0], theirs[0], window)]  # nearly always, so worth a shortcut
    if not ours or not theirs:
        alone = [Finding(Kind.MISSING, o, None) for o in ours[:1]]
        alone += [Finding(Kind.MISSING, None, t) for t in theirs[:1]]
        return alone + _duplicates(ours[1:], theirs[1:])

    findings: list[Finding] = []
    pairs, ours, theirs = _pair_by(attrgetter("currency", "amount"), ours, theirs, window)
    findings += [Finding(Kind.MATCHED, o, t) for o, t in pairs]
    for kind, by in ((Kind.TIMING, attrgetter("currency", "amount")), (Kind.AMOUNT, attrgetter("currency"))):
        pairs, ours, theirs = _pair_by(by, ours, theirs, window=None)
        findings += [Finding(kind, o, t) for o, t in pairs]

    both = min(len(ours), len(theirs))
    findings += [Finding(Kind.CURRENCY, o, t) for o, t in zip(ours[:both], theirs[:both], strict=True)]
    return findings + _duplicates(ours[both:], theirs[both:])


def _compare_pair(ours: Record, theirs: Record, window: timedelta) -> Finding:
    if ours.currency != theirs.currency:
        kind = Kind.CURRENCY
    elif ours.amount != theirs.amount:
        kind = Kind.AMOUNT
    elif abs(ours.at - theirs.at) > window:
        kind = Kind.TIMING
    else:
        kind = Kind.MATCHED
    return Finding(kind, ours, theirs)


def _compare_leftovers(ours: list[Record], theirs: list[Record], window: timedelta) -> list[Finding]:
    pairs, ours, theirs = _pair_by(
        attrgetter("currency", "amount"), sorted(ours, key=_BY_TIME), sorted(theirs, key=_BY_TIME), window
    )
    return (
        [Finding(Kind.PROBABLE, o, t) for o, t in pairs]
        + [Finding(Kind.MISSING, o, None) for o in ours]
        + [Finding(Kind.MISSING, None, t) for t in theirs]
    )


def _duplicates(ours: list[Record], theirs: list[Record]) -> list[Finding]:
    return [Finding(Kind.DUPLICATE, o, None) for o in ours] + [
        Finding(Kind.DUPLICATE, None, t) for t in theirs
    ]


type _Pairs = list[tuple[Record, Record]]


def _pair_by(
    by: Callable[[Record], Hashable], ours: list[Record], theirs: list[Record], window: timedelta | None
) -> tuple[_Pairs, list[Record], list[Record]]:
    """Pairs records for which `by` agrees, up to `window` apart (None: any distance).

    Returns the pairs and what is left on each side. Both lists must be in time order.
    Walking along them and pairing the earliest two that fit gives as many pairs as
    possible; always taking the closest two would not.
    """
    pairs: _Pairs = []
    ours_left: list[Record] = []
    theirs_left: list[Record] = []
    our_groups, their_groups = _group(ours, by), _group(theirs, by)
    for value in our_groups.keys() | their_groups.keys():
        o, t = our_groups.get(value, []), their_groups.get(value, [])
        i = j = 0
        while i < len(o) and j < len(t):
            if window is None or abs(o[i].at - t[j].at) <= window:
                pairs.append((o[i], t[j]))
                i += 1
                j += 1
            elif o[i].at < t[j].at:
                ours_left.append(o[i])
                i += 1
            else:
                theirs_left.append(t[j])
                j += 1
        ours_left += o[i:]
        theirs_left += t[j:]
    return pairs, sorted(ours_left, key=_BY_TIME), sorted(theirs_left, key=_BY_TIME)


def _in_order(records: Iterable[Record], side: str) -> list[Record]:
    ordered = sorted(records, key=_BY_TIME)
    seen: set[str] = set()
    for record in ordered:
        if record.id in seen:
            raise ValueError(f"{side}: the ID {record.id} is used twice")
        seen.add(record.id)
    return ordered


def _group[T: Hashable](records: Iterable[Record], by: Callable[[Record], T]) -> dict[T, list[Record]]:
    groups: defaultdict[T, list[Record]] = defaultdict(list)
    for record in records:
        groups[by(record)].append(record)
    return dict(groups)


_BY_TIME = attrgetter("at", "id")


def _reading_order(finding: Finding) -> tuple[int, datetime, bool, str, str]:
    record = finding.ours or finding.theirs
    assert record is not None
    return (
        PRIORITY[finding.kind],
        record.at,
        finding.ours is None,
        record.id,
        finding.theirs.id if finding.theirs else "",
    )
