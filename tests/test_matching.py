"""The matching rules, one example each."""

from datetime import UTC, datetime, timedelta

import pytest

from reconcile.matching import Finding, Kind, Record, reconcile

NOON = datetime(2026, 1, 1, 12, tzinfo=UTC)
DAY = timedelta(days=1)


def record(
    id: str,
    amount: int = 1000,
    *,
    key: str | None = None,
    currency: str = "USD",
    after: timedelta = timedelta(),
) -> Record:
    return Record(id=id, key=key, amount=amount, currency=currency, at=NOON + after)


def run(ours: list[Record], theirs: list[Record]) -> list[tuple[Kind, str | None, str | None]]:
    """Findings as (kind, our id, their id), which is easy to compare."""

    def ids(finding: Finding) -> tuple[Kind, str | None, str | None]:
        return (
            finding.kind,
            finding.ours.id if finding.ours else None,
            finding.theirs.id if finding.theirs else None,
        )

    return [ids(finding) for finding in reconcile(ours, theirs, window=DAY).findings]


def test_same_key_amount_and_day_is_a_match() -> None:
    assert run([record("o1", key="pay_1")], [record("t1", key="pay_1", after=timedelta(hours=3))]) == [
        (Kind.MATCHED, "o1", "t1")
    ]


def test_same_key_but_another_amount() -> None:
    assert run([record("o1", 1000, key="pay_1")], [record("t1", 970, key="pay_1")]) == [
        (Kind.AMOUNT, "o1", "t1")
    ]


def test_same_key_but_another_currency() -> None:
    assert run([record("o1", key="pay_1")], [record("t1", key="pay_1", currency="EUR")]) == [
        (Kind.CURRENCY, "o1", "t1")
    ]


def test_same_key_but_too_far_apart_in_time() -> None:
    assert run([record("o1", key="pay_1")], [record("t1", key="pay_1", after=DAY * 2)]) == [
        (Kind.TIMING, "o1", "t1")
    ]


def test_the_window_includes_its_edge() -> None:
    assert run([record("o1", key="pay_1")], [record("t1", key="pay_1", after=DAY)]) == [
        (Kind.MATCHED, "o1", "t1")
    ]


def test_rows_only_one_side_has() -> None:
    assert run([record("o1", key="pay_1")], [record("t1", 500, key="pay_2")]) == [
        (Kind.MISSING, "o1", None),
        (Kind.MISSING, None, "t1"),
    ]


def test_a_second_copy_of_a_key_is_a_duplicate() -> None:
    ours = [record("o1", key="pay_1"), record("o2", key="pay_1", after=timedelta(minutes=1))]

    assert run(ours, [record("t1", key="pay_1")]) == [
        (Kind.DUPLICATE, "o2", None),
        (Kind.MATCHED, "o1", "t1"),
    ]


def test_copies_that_the_other_side_lacks_are_missing_once() -> None:
    ours = [record("o1", key="pay_1"), record("o2", key="pay_1", after=timedelta(minutes=1))]

    assert run(ours, []) == [(Kind.MISSING, "o1", None), (Kind.DUPLICATE, "o2", None)]


def test_among_copies_the_exact_one_is_matched() -> None:
    # Paired in order, this would report two wrong amounts instead of one match.
    ours = [record("o1", 1000, key="pay_1"), record("o2", 700, key="pay_1", after=timedelta(minutes=1))]
    theirs = [record("t1", 700, key="pay_1")]

    assert run(ours, theirs) == [(Kind.DUPLICATE, "o1", None), (Kind.MATCHED, "o2", "t1")]


def test_without_a_shared_key_the_same_amount_and_time_is_only_probable() -> None:
    assert run([record("o1")], [record("t1", key="ch_9", after=timedelta(hours=1))]) == [
        (Kind.PROBABLE, "o1", "t1")
    ]


def test_probable_needs_the_same_currency_and_time() -> None:
    assert Kind.PROBABLE not in {kind for kind, _, _ in run([record("o1")], [record("t1", currency="EUR")])}
    assert Kind.PROBABLE not in {kind for kind, _, _ in run([record("o1")], [record("t1", after=DAY * 2)])}


def test_a_key_match_wins_over_a_probable_one() -> None:
    ours = [record("o1", key="pay_1"), record("o2")]
    theirs = [record("t1", key="pay_1", after=timedelta(hours=5)), record("t2")]

    assert run(ours, theirs) == [(Kind.PROBABLE, "o2", "t2"), (Kind.MATCHED, "o1", "t1")]


def test_a_duplicate_is_never_explained_away_as_probable() -> None:
    # t2 has the same amount as our duplicate, but a double booking must stay visible.
    ours = [record("o1", key="pay_1"), record("o2", key="pay_1", after=timedelta(minutes=1))]
    theirs = [record("t1", key="pay_1"), record("t2", key="other")]

    assert (Kind.DUPLICATE, "o2", None) in run(ours, theirs)


def test_probable_pairs_as_many_as_possible() -> None:
    # Taking the closest pair first (o2 with t1) would strand both others.
    ours = [record("o1", after=timedelta(hours=0)), record("o2", after=timedelta(hours=20))]
    theirs = [record("t1", after=timedelta(hours=22)), record("t2", after=timedelta(hours=40))]

    assert run(ours, theirs) == [(Kind.PROBABLE, "o1", "t1"), (Kind.PROBABLE, "o2", "t2")]


def test_problems_come_before_matches() -> None:
    kinds = [
        kind
        for kind, _, _ in run(
            [record("o1", key="a"), record("o2", 5, key="b"), record("o3", 7, key="c")],
            [record("t1", key="a"), record("t2", 6, key="b")],
        )
    ]

    assert kinds == [Kind.MISSING, Kind.AMOUNT, Kind.MATCHED]


def test_totals_and_the_reason_for_the_difference() -> None:
    report = reconcile(
        [record("o1", 1000, key="a"), record("o2", 500, key="b"), record("o3", 300, key="c", currency="EUR")],
        [record("t1", 970, key="a")],
        window=DAY,
    )

    usd, eur = report.totals["USD"], report.totals["EUR"]
    assert (usd.ours, usd.theirs, usd.difference) == (1500, 970, 530)
    assert usd.explained_by == {Kind.AMOUNT: 30, Kind.MISSING: 500}
    assert (eur.ours, eur.theirs, eur.explained_by) == (300, 0, {Kind.MISSING: 300})
    assert not report.clean


def test_a_clean_report() -> None:
    assert reconcile([record("o1", key="a")], [record("t1", key="a")], window=DAY).clean
    assert reconcile([], [], window=DAY).clean


def test_a_probable_match_is_not_clean() -> None:
    assert not reconcile([record("o1")], [record("t1")], window=DAY).clean


def test_bad_input_is_refused() -> None:
    with pytest.raises(ValueError, match="o1"):
        reconcile([record("o1"), record("o1", key="x")], [], window=DAY)
    with pytest.raises(ValueError, match="window"):
        reconcile([], [], window=-DAY)
    with pytest.raises(ValueError, match="time zone"):
        Record(id="o1", amount=1, currency="USD", at=datetime(2026, 1, 1))  # noqa: DTZ001


def test_leftovers_are_paired_in_time_order_whatever_their_key() -> None:
    # Rows without a key are set aside before those with one, so o1 arrives ahead of the earlier o2.
    ours = [record("o1", after=timedelta(hours=10)), record("o2", key="x")]
    theirs = [record("t1"), record("t2", after=timedelta(hours=10))]

    report = reconcile(ours, theirs, window=timedelta(hours=1))

    assert [(f.kind, f.ours and f.ours.id, f.theirs and f.theirs.id) for f in report.findings] == [
        (Kind.PROBABLE, "o2", "t1"),
        (Kind.PROBABLE, "o1", "t2"),
    ]
