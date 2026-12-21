import json
from pathlib import Path

import pytest

from reconcile.cli import main

HEADER = "id,key,amount,currency,at\n"


@pytest.fixture
def files(tmp_path: Path) -> tuple[str, str]:
    ours, theirs = tmp_path / "ours.csv", tmp_path / "theirs.csv"
    ours.write_text(
        HEADER
        + "o1,pay_1,100.00,USD,2026-01-01T10:00Z\n"
        + "o2,pay_2,50.00,USD,2026-01-01T11:00Z\n"
        + "o3,pay_3,20.00,USD,2026-01-01T12:00Z\n"
    )
    theirs.write_text(
        HEADER + "t1,pay_1,100.00,USD,2026-01-01T10:01Z\nt2,pay_2,48.50,USD,2026-01-01T11:01Z\n"
    )
    return str(ours), str(theirs)


def test_differences(files: tuple[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main([*files]) == 1

    out = capsys.readouterr().out
    for part in (
        "USD: ours 170.00, theirs 148.50, difference 21.50",
        "20.00 from rows only one side has",
        "1.50 from amounts that differ",
        "o3 (pay_3): 20.00 USD is only in ours",
        "o2 and t2 (pay_2): 50.00 USD in ours, 48.50 USD in theirs",
        "1 matched",
    ):
        assert part in out


def test_agreement(files: tuple[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main([files[0], files[0]]) == 0
    assert "Everything matches" in capsys.readouterr().out


def test_json(files: tuple[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main([*files, "--json"]) == 1

    report = json.loads(capsys.readouterr().out)
    assert report["clean"] is False
    assert report["counts"]["missing"] == 1
    assert report["totals"]["USD"]["difference"] == "21.50"
    assert report["findings"][0]["kind"] == "missing"
    assert report["findings"][0]["ours"]["amount"] == "20.00"
    assert report["findings"][0]["theirs"] is None


def test_the_window_can_be_set(files: tuple[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    main([*files, "--window", "30s"])
    assert "2026-01-01 10:00" in capsys.readouterr().out  # pay_1 is a minute apart

    with pytest.raises(SystemExit) as caught:
        main([*files, "--window", "soon"])
    assert caught.value.code == 2


def test_bad_files_exit_with_2(files: tuple[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main([files[0], "nope.csv"]) == 2
    assert "nope.csv" in capsys.readouterr().err


def test_an_id_used_twice_exits_with_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    file = tmp_path / "twice.csv"
    file.write_text(HEADER + "o1,a,1,USD,2026-01-01\no1,b,2,USD,2026-01-01\n")

    assert main([str(file), str(file)]) == 2
    assert "ours: the ID o1 is used twice" in capsys.readouterr().err


def test_a_long_list_says_how_much_it_leaves_out(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ours, theirs = tmp_path / "ours.csv", tmp_path / "theirs.csv"
    ours.write_text(HEADER + "".join(f"o{n},k{n},1,USD,2026-01-01\n" for n in range(5)))
    theirs.write_text(HEADER)

    main([str(ours), str(theirs), "--limit", "2"])

    out = capsys.readouterr().out
    assert out.count("is only in ours") == 2
    assert "and 3 more" in out
