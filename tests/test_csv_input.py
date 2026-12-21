import io
from datetime import UTC, datetime

import pytest

from reconcile.csv_input import CsvError, read_records
from reconcile.matching import Record

HEADER = "id,key,amount,currency,at\n"


def read(text: str) -> list[Record]:
    return read_records(io.StringIO(text), "ours.csv")


def test_reads_rows() -> None:
    assert read(HEADER + "o1,pay_1,12.34,usd,2026-01-01T12:00:00Z\no2,,5,USD,2026-01-01 14:30\n") == [
        Record("o1", 1234, "USD", datetime(2026, 1, 1, 12, tzinfo=UTC), "pay_1"),
        Record("o2", 500, "USD", datetime(2026, 1, 1, 14, 30, tzinfo=UTC), None),
    ]


def test_columns_may_be_in_any_order_with_extras() -> None:
    text = "Amount,note,Currency,ID,At\n5,hello,USD,o1,2026-01-01T00:00:00+06:00\n"

    assert read(text) == [Record("o1", 500, "USD", datetime(2025, 12, 31, 18, tzinfo=UTC))]


def test_an_excel_byte_order_mark_is_ignored() -> None:
    assert len(read("\ufeff" + HEADER + "o1,,5,USD,2026-01-01\n")) == 1


def test_every_problem_is_reported_with_its_line() -> None:
    with pytest.raises(CsvError) as caught:
        read(
            HEADER
            + "o1,,5,USD,2026-01-01\n,,5,USD,2026-01-01\no3,,x,USD,2026-01-01\n"
            + "o4,,5,USD,yesterday\no5,,5,US,2026-01-01\n"
        )

    message = str(caught.value)
    for part in ("line 3: id is empty", "line 4", "'x'", "line 5", "yesterday", "line 6", "US"):
        assert part in message
    assert "line 2" not in message


def test_a_missing_column_is_named() -> None:
    with pytest.raises(CsvError, match="currency"):
        read("id,amount,at\no1,5,2026-01-01\n")


def test_an_empty_file_is_refused() -> None:
    with pytest.raises(CsvError, match="empty"):
        read("")


def test_many_problems_are_cut_short() -> None:
    with pytest.raises(CsvError, match="and 90 more"):
        read(HEADER + "o1,,x,USD,2026-01-01\n" * 100)


def test_a_row_with_too_few_or_too_many_values() -> None:
    with pytest.raises(CsvError) as caught:
        read(HEADER + "o1,,5,USD\no2,,1,000,USD,2026-01-01\n")

    assert "line 2: 4 values for 5 columns" in str(caught.value)
    assert "line 3: 6 values for 5 columns" in str(caught.value)


def test_numbers_and_dates_too_extreme_to_handle_are_refused() -> None:
    with pytest.raises(CsvError) as caught:
        read(HEADER + f"o1,,{'9' * 5000},USD,2026-01-01\no2,,1,USD,0001-01-01T00:00:00+14:00\n")

    message = str(caught.value)
    assert "line 2: amount" in message
    assert "line 3: time" in message
    assert len(message) < 500  # the bad value is not repeated in full
