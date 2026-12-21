"""The README shows real output, so it has to stay real."""

from pathlib import Path

import pytest

from reconcile.cli import main

ROOT = Path(__file__).parent.parent


def test_the_readme_example(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(ROOT)
    main(["examples/ours.csv", "examples/theirs.csv"])

    assert f"```text\n{capsys.readouterr().out}```" in Path("README.md").read_text(encoding="utf-8")
