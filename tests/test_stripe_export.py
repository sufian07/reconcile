"""The Stripe script, against a stand-in for Stripe's API."""

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import parse_qs, urlparse

import pytest

from stripe_export import main

SESSIONS: list[dict[str, Any]] = [
    {
        "id": f"cs_test_{n}",
        "amount_total": 100 * n,
        "currency": "usd",
        "created": 1767225600 + n,
        "payment_status": "paid" if n != 2 else "unpaid",
        "payment_intent": f"pi_{n}",
    }
    for n in range(1, 6)
]
SESSIONS[3]["payment_intent"] = None  # a free checkout has none


class FakeStripe(BaseHTTPRequestHandler):
    seen: ClassVar[list[dict[str, list[str]]]] = []

    def do_GET(self) -> None:
        url = urlparse(self.path)
        query = parse_qs(url.query)
        FakeStripe.seen.append({**query, "auth": [self.headers.get("Authorization", "")]})
        assert url.path == "/v1/checkout/sessions"
        after = query.get("starting_after", [None])[0]
        start = 0 if after is None else next(i for i, s in enumerate(SESSIONS) if s["id"] == after) + 1
        page = SESSIONS[start : start + 2]  # two at a time, to need several pages
        body = json.dumps({"data": page, "has_more": start + 2 < len(SESSIONS)}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def stripe() -> Iterator[str]:
    FakeStripe.seen = []
    server = HTTPServer(("127.0.0.1", 0), FakeStripe)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_writes_every_paid_checkout(stripe: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_abc")
    out = tmp_path / "stripe.csv"

    assert main([str(out), "--api", stripe]) == 0

    assert out.read_text(encoding="utf-8").splitlines() == [
        "id,key,amount,currency,at",
        "pi_1,cs_test_1,1.00,USD,2026-01-01T00:00:01+00:00",
        "pi_3,cs_test_3,3.00,USD,2026-01-01T00:00:03+00:00",
        "cs_test_4,cs_test_4,4.00,USD,2026-01-01T00:00:04+00:00",
        "pi_5,cs_test_5,5.00,USD,2026-01-01T00:00:05+00:00",
    ]
    assert len(FakeStripe.seen) == 3
    assert all(
        page["status"] == ["complete"] and page["auth"] == ["Bearer sk_test_abc"] for page in FakeStripe.seen
    )


def test_only_test_mode_keys(
    stripe: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for key in ("sk_live_abc", "rk_live_abc", ""):
        monkeypatch.setenv("STRIPE_SECRET_KEY", key)
        assert main([str(tmp_path / "out.csv"), "--api", stripe]) == 2
    assert FakeStripe.seen == []
    assert "test-mode key" in capsys.readouterr().err
    assert not (tmp_path / "out.csv").exists()


def test_since(stripe: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_abc")
    main([str(tmp_path / "out.csv"), "--api", stripe, "--since", "2026-01-01T00:00:03Z"])

    assert FakeStripe.seen[0]["created[gte]"] == ["1767225603"]
