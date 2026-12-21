"""The whole command, on files whose faults are known in advance."""

import json
from pathlib import Path

import pytest

from generate import FAULTS, generate
from reconcile.cli import main


def test_finds_exactly_the_planted_faults(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    planted = generate(tmp_path, rows=12_000)
    assert all(planted[fault] == 2 for fault in FAULTS)

    assert main([str(tmp_path / "ours.csv"), str(tmp_path / "theirs.csv"), "--window", "1h", "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["counts"] == planted
