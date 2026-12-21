"""Rules that must hold for any input, checked against thousands of invented ones.

The generated data is deliberately cramped: few keys, amounts and hours, so that
duplicates, collisions and near misses happen all the time.
"""

from collections import Counter
from datetime import UTC, datetime, timedelta
from random import Random

from hypothesis import given
from hypothesis import strategies as st

from reconcile.matching import Finding, Kind, Record, Report, reconcile

START = datetime(2026, 1, 1, tzinfo=UTC)


@st.composite
def side(draw: st.DrawFn, prefix: str, *, keys: bool = True) -> list[Record]:
    rows = draw(
        st.lists(
            st.tuples(
                st.sampled_from(["a", "b", "c", None]) if keys else st.none(),
                st.sampled_from([-100, 0, 100, 200]),
                st.sampled_from(["USD", "EUR"]),
                st.integers(0, 12),
            ),
            max_size=8,
        )
    )
    return [
        Record(id=f"{prefix}{n}", key=key, amount=amount, currency=currency, at=START + timedelta(hours=hour))
        for n, (key, amount, currency, hour) in enumerate(rows)
    ]


windows = st.integers(0, 6).map(lambda hours: timedelta(hours=hours))
both_sides = {"ours": side("o"), "theirs": side("t"), "window": windows}


def pairs(report: Report) -> Counter[tuple[Kind, str | None, str | None]]:
    def ids(finding: Finding) -> tuple[Kind, str | None, str | None]:
        return (
            finding.kind,
            finding.ours.id if finding.ours else None,
            finding.theirs.id if finding.theirs else None,
        )

    return Counter(map(ids, report.findings))


@given(**both_sides)
def test_every_row_is_accounted_for_exactly_once(
    ours: list[Record], theirs: list[Record], window: timedelta
) -> None:
    findings = reconcile(ours, theirs, window=window).findings

    assert Counter(f.ours.id for f in findings if f.ours) == Counter(r.id for r in ours)
    assert Counter(f.theirs.id for f in findings if f.theirs) == Counter(r.id for r in theirs)


@given(**both_sides)
def test_every_cent_of_difference_is_explained(
    ours: list[Record], theirs: list[Record], window: timedelta
) -> None:
    report = reconcile(ours, theirs, window=window)

    for currency in ("USD", "EUR"):
        expected = sum(r.amount for r in ours if r.currency == currency)
        expected -= sum(r.amount for r in theirs if r.currency == currency)
        total = report.totals.get(currency)
        assert (total.difference if total else 0) == expected
        assert (sum(total.explained_by.values()) if total else 0) == expected


@given(**both_sides, seed=st.integers())
def test_the_order_of_rows_never_matters(
    ours: list[Record], theirs: list[Record], window: timedelta, seed: int
) -> None:
    before = reconcile(ours, theirs, window=window)
    Random(seed).shuffle(ours)
    Random(seed + 1).shuffle(theirs)

    assert reconcile(ours, theirs, window=window) == before


@given(**both_sides)
def test_swapping_the_sides_mirrors_the_report(
    ours: list[Record], theirs: list[Record], window: timedelta
) -> None:
    there = pairs(reconcile(ours, theirs, window=window))
    back = pairs(reconcile(theirs, ours, window=window))

    assert back == Counter({(kind, t, o): n for (kind, o, t), n in there.items()})


@given(rows=side("x"), window=windows)
def test_a_record_agrees_with_itself(rows: list[Record], window: timedelta) -> None:
    kinds = Counter(f.kind for f in reconcile(rows, rows, window=window).findings)

    with_key = sum(r.key is not None for r in rows)
    assert kinds == +Counter({Kind.MATCHED: with_key, Kind.PROBABLE: len(rows) - with_key})


@given(**both_sides)
def test_each_finding_is_true(ours: list[Record], theirs: list[Record], window: timedelta) -> None:
    for finding in reconcile(ours, theirs, window=window).findings:
        o, t = finding.ours, finding.theirs
        if finding.kind in (Kind.MISSING, Kind.DUPLICATE):
            assert (o is None) != (t is None)
            continue
        assert o is not None
        assert t is not None
        same_key = o.key is not None and o.key == t.key
        in_window = abs(o.at - t.at) <= window
        facts = (same_key, o.currency == t.currency, o.amount == t.amount, in_window)
        match finding.kind:
            case Kind.MATCHED:
                assert facts == (True, True, True, True)
            case Kind.TIMING:
                assert facts == (True, True, True, False)
            case Kind.AMOUNT:
                assert facts[:3] == (True, True, False)
            case Kind.CURRENCY:
                assert facts[:2] == (True, False)
            case Kind.PROBABLE:
                assert facts[1:] == (True, True, True)


@given(**both_sides)
def test_nothing_with_a_partner_is_called_missing(
    ours: list[Record], theirs: list[Record], window: timedelta
) -> None:
    missing = [f for f in reconcile(ours, theirs, window=window).findings if f.kind is Kind.MISSING]

    for o in (f.ours for f in missing if f.ours):
        for t in (f.theirs for f in missing if f.theirs):
            assert o.key is None or o.key != t.key
            assert (o.amount, o.currency) != (t.amount, t.currency) or abs(o.at - t.at) > window


@given(ours=side("o", keys=False), theirs=side("t", keys=False), window=windows)
def test_no_other_pairing_finds_more_probable_matches(
    ours: list[Record], theirs: list[Record], window: timedelta
) -> None:
    found = sum(f.kind is Kind.PROBABLE for f in reconcile(ours, theirs, window=window).findings)

    assert found == largest_pairing(ours, theirs, window)


def largest_pairing(ours: list[Record], theirs: list[Record], window: timedelta) -> int:
    """The best possible, by a slow textbook method (augmenting paths) unlike the real one."""
    partner: dict[int, int] = {}

    def place(o: int, tried: set[int]) -> bool:
        for t, row in enumerate(theirs):
            fits = (row.amount, row.currency) == (ours[o].amount, ours[o].currency)
            if not fits or abs(row.at - ours[o].at) > window or t in tried:
                continue
            tried.add(t)
            if t not in partner or place(partner[t], tried):
                partner[t] = o
                return True
        return False

    return sum(place(o, set()) for o in range(len(ours)))
