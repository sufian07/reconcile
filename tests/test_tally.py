from datetime import UTC, datetime, timedelta

from hypothesis import given
from hypothesis import strategies as st

from reconcile.matching import Finding, Kind, Record, reconcile
from reconcile.web.tally import NARROWEST, NOTCHES, STICKS, WIDEST, alone, sticks

NOON = datetime(2026, 1, 1, 12, tzinfo=UTC)


def record(id: str, amount: int, currency: str = "USD", hours: int = 0, key: str | None = None) -> Record:
    return Record(id, amount, currency, NOON + timedelta(hours=hours), key)


def test_a_larger_sum_is_a_wider_notch() -> None:
    small, large = record("a", 5000, key="a"), record("b", 10000, hours=1, key="b")

    stick = sticks(reconcile([large, small], [small, large], window=timedelta()))["USD"]

    assert [notch.ours.width for notch in stick.notches] == [WIDEST / 2, WIDEST]  # in order of time
    assert all(notch.ours == notch.theirs for notch in stick.notches)


def test_a_missing_side_leaves_a_mark_of_the_same_size() -> None:
    notch = alone(Finding(Kind.MISSING, None, record("a", 500)), 32)

    assert notch.ours.absent
    assert not notch.theirs.absent
    assert (notch.ours.x, notch.ours.width) == (notch.theirs.x, notch.theirs.width)


def test_a_difference_of_one_cent_can_be_seen() -> None:
    notch = alone(Finding(Kind.AMOUNT, record("a", 1_000_000), record("b", 1_000_001)), 32)

    assert notch.theirs.width >= notch.ours.width + 2.9
    assert notch.theirs.x == notch.ours.x


def test_the_later_side_is_further_along() -> None:
    early, late = record("a", 5), record("b", 5, hours=9)

    assert alone(Finding(Kind.TIMING, early, late), 32).theirs.x > 10
    for ours, theirs in ((early, late), (late, early)):
        notch = alone(Finding(Kind.TIMING, ours, theirs), 32)
        assert (notch.ours.x < notch.theirs.x) == (ours is early)


def test_two_currencies_are_on_two_sticks() -> None:
    ours, theirs = record("a", 100, "USD", key="k"), record("b", 15_000, "JPY", key="k")

    drawn = sticks(reconcile([ours], [theirs], window=timedelta()))

    assert drawn["USD"].notches[0].theirs.absent
    assert drawn["JPY"].notches[0].ours.absent
    pair = alone(Finding(Kind.CURRENCY, ours, theirs), 32)
    assert pair.ours.width == pair.theirs.width


def test_a_crowded_stick_keeps_the_problems() -> None:
    matched = [record(f"m{n}", 100, key=f"m{n}") for n in range(100)]
    extra = record("x", 100, hours=5, key="x")

    stick = sticks(reconcile([*matched, extra], matched, window=timedelta()))["USD"]

    assert (len(stick.notches), stick.total) == (NOTCHES, 101)
    assert Kind.MISSING in [notch.finding.kind for notch in stick.notches]


def test_only_a_few_currencies_are_drawn() -> None:
    many = [record(code, 1, code) for code in ("AUD", "BDT", "CHF", "DKK", "EUR", "GBP")]

    assert len(sticks(reconcile(many, many, window=timedelta()))) == STICKS


amounts = st.integers(-(10**17), 10**17)
sides = st.lists(st.tuples(amounts, st.integers(0, 50), st.sampled_from(["USD", "JPY", "KWD"])), max_size=30)


@given(sides, sides)
def test_every_notch_fits_its_stick(
    ours: list[tuple[int, int, str]], theirs: list[tuple[int, int, str]]
) -> None:
    left, right = (
        [record(str(n), amount, currency, hours, str(n)) for n, (amount, hours, currency) in enumerate(side)]
        for side in (ours, theirs)
    )

    for stick in sticks(reconcile(left, right, window=timedelta(hours=2))).values():
        for notch in stick.notches:
            for cut in (notch.ours, notch.theirs):
                assert NARROWEST <= cut.width <= WIDEST + 3
                assert 90 < cut.x < cut.x + cut.width < stick.width
