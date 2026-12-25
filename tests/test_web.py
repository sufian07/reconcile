import re
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import pytest
from starlette.testclient import TestClient

from reconcile.matching import Report
from reconcile.web.app import create_app

HEADER = "id,key,amount,currency,at\n"
OURS = HEADER + "o1,pay_1,10.00,USD,2026-01-01\no2,pay_2,5.00,USD,2026-01-01\n"
THEIRS = HEADER + "t1,pay_1,10.00,USD,2026-01-01\n"
EXAMPLES = Path(__file__).parent.parent / "examples"


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app(max_bytes=20_000)) as client:
        yield client


def files(ours: str | bytes, theirs: str | bytes) -> dict[str, tuple[str, str | bytes, str]]:
    return {"ours": ("ours.csv", ours, "text/csv"), "theirs": ("theirs.csv", theirs, "text/csv")}


def test_the_page_has_a_form(client: TestClient) -> None:
    page = client.get("/")

    assert page.status_code == 200
    assert 'enctype="multipart/form-data"' in page.text
    assert page.text.count('type="file"') == 2


def test_a_report_as_a_page(client: TestClient) -> None:
    page = client.post("/report", files=files(OURS, THEIRS), data={"window": "1d"})

    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    for part in ("Only on one side", "o2", "pay_2", "5.00", "15.00", "10.00"):
        assert part in page.text


def test_agreement_as_a_page(client: TestClient) -> None:
    assert "Everything matches" in client.post("/report", files=files(OURS, OURS)).text


def test_a_report_as_json(client: TestClient) -> None:
    response = client.post("/api/report", files=files(OURS, THEIRS))

    assert response.status_code == 200
    report = response.json()
    assert report["clean"] is False
    assert report["counts"]["matched"] == 1
    assert report["totals"]["USD"]["difference"] == "5.00"
    assert [f["ours"]["id"] for f in report["findings"]] == ["o2"]


def test_the_window_is_used(client: TestClient) -> None:
    later = THEIRS.replace("2026-01-01", "2026-01-01T05:00:00Z")

    def timing(window: str) -> int:
        report = client.post("/api/report", files=files(OURS, later), data={"window": window}).json()
        return int(report["counts"]["timing"])

    assert (timing("6h"), timing("1h")) == (0, 1)


def test_the_front_page_shows_a_stick_but_no_report(client: TestClient) -> None:
    page = client.get("/").text

    assert page.count('class="stick"') == 1
    assert "data-finding" not in page
    assert 'href="#' not in page


def test_every_notch_leads_to_its_finding(client: TestClient) -> None:
    page = client.get("/example").text

    places = re.findall('<a href="#([^"]+)"', page)
    assert len(places) == 6
    for place in places:
        assert page.count(f'id="{place}"') == 1


def test_the_page_says_how_far_two_sides_differ(client: TestClient) -> None:
    page = client.get("/example").text

    assert "18.00 more in ours" in page
    assert "2 days 15 h apart" in page


def test_the_page_can_load_all_it_uses(client: TestClient) -> None:
    for path, kind in (("/style.css", "text/css"), ("/grenze.woff2", "font/"), ("/icon.svg", "image/svg")):
        assert client.get(path).headers["content-type"].startswith(kind)
    page = client.get("/example").text
    assert "style=" not in page  # the security headers would block these
    assert "<script" not in page


def test_the_example_needs_no_upload(client: TestClient) -> None:
    page = client.get("/example")

    assert page.status_code == 200
    assert "order-104" in page.text
    assert client.get("/example/ours.csv").text == (EXAMPLES / "ours.csv").read_text(encoding="utf-8")
    assert client.get("/example/theirs.csv").headers["content-type"].startswith("text/csv")


@pytest.mark.parametrize(
    ("ours", "window", "message"),
    [
        (HEADER + "o1,,lots,USD,2026-01-01\n", "1d", "line 2"),
        ("", "1d", "ours: the file is empty"),
        (b"\xff\xfe\x00", "1d", "not a UTF-8 text file"),
        (HEADER + "o1,,1,USD,2026-01-01\no1,,1,USD,2026-01-01\n", "1d", "used twice"),
        (OURS, "soon", "is not a time"),
    ],
)
def test_a_file_that_cannot_be_used(client: TestClient, ours: str | bytes, window: str, message: str) -> None:
    page = client.post("/report", files=files(ours, THEIRS), data={"window": window})
    api = client.post("/api/report", files=files(ours, THEIRS), data={"window": window})

    assert (page.status_code, api.status_code) == (422, 422)
    assert message in api.json()["error"]
    assert 'role="alert"' in page.text
    assert 'type="file"' in page.text  # the form is there to try again


def test_a_missing_file(client: TestClient) -> None:
    only_ours = {"ours": files(OURS, THEIRS)["ours"]}

    page, api = client.post("/report", files=only_ours), client.post("/api/report", files=only_ours)

    assert (page.status_code, api.status_code) == (422, 422)
    assert "Choose both files" in page.text
    assert "both files" in api.json()["error"]


def test_a_form_sent_without_choosing_files(client: TestClient) -> None:
    # This is what a browser sends then: file fields with an empty name.
    body = "".join(
        f'--x\r\nContent-Disposition: form-data; name="{name}"; filename=""\r\n'
        "Content-Type: application/octet-stream\r\n\r\n\r\n"
        for name in ("ours", "theirs")
    )
    page = client.post(
        "/report", content=body + "--x--\r\n", headers={"content-type": "multipart/form-data; boundary=x"}
    )

    assert page.status_code == 422
    assert "Choose both files" in page.text


def test_html_in_a_file_is_only_text(client: TestClient) -> None:
    attack = "<script>alert(1)</script>"
    row = HEADER + f"{attack},{attack},1.00,USD,2026-01-01\n"

    assert attack not in client.post("/report", files=files(row, THEIRS)).text
    assert attack not in client.post("/report", files=files(row.replace("1.00", attack), THEIRS)).text


def test_uploads_have_a_limit(client: TestClient) -> None:
    page = client.post("/report", files=files(OURS + "x" * 20_000, THEIRS))
    assert page.status_code == 413
    assert "too large" in page.text

    api = client.post("/api/report", files=files(OURS + "x" * 20_000, THEIRS))
    assert api.status_code == 413
    assert "too large" in api.json()["error"]


def test_the_limit_holds_when_the_size_is_not_announced(client: TestClient) -> None:
    sent = 0

    def endless() -> Iterator[bytes]:
        nonlocal sent
        yield b'--x\r\nContent-Disposition: form-data; name="ours"; filename="a"\r\n\r\n'
        for _ in range(100):
            sent += 1000
            yield b"x" * 1000

    response = client.post(
        "/api/report", content=endless(), headers={"content-type": "multipart/form-data; boundary=x"}
    )

    assert response.status_code == 413


def test_a_long_report_is_cut_short_on_the_page_only(client: TestClient) -> None:
    many = HEADER + "".join(f"o{n},k{n},1,USD,2026-01-01\n" for n in range(150))

    page = client.post("/report", files=files(many, HEADER))
    assert page.text.count("<tr data-finding>") == 100
    assert "50 more" in page.text
    assert len(client.post("/api/report", files=files(many, HEADER)).json()["findings"]) == 150


def test_headers_keep_the_report_private(client: TestClient) -> None:
    response = client.post("/report", files=files(OURS, THEIRS))

    assert response.headers["cache-control"] == "no-store"
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"


def test_health_and_unknown_pages(client: TestClient) -> None:
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/nope").status_code == 404
    assert client.get("/example/secrets.csv").status_code == 404


def test_one_comparison_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    started, finish = Event(), Event()

    def slow(report: Report) -> dict[str, object]:
        started.set()
        assert finish.wait(10)
        return {}

    monkeypatch.setattr("reconcile.web.app.as_json", slow)
    with TestClient(create_app(wait_seconds=0.05)) as client, ThreadPoolExecutor() as pool:
        first = pool.submit(client.post, "/api/report", files=files(OURS, THEIRS))
        try:
            assert started.wait(10)
            second = client.post("/api/report", files=files(OURS, THEIRS))
        finally:
            finish.set()

    assert (first.result().status_code, second.status_code) == (200, 503)
    assert "Try again" in second.json()["error"]


def test_a_failed_comparison_makes_room_for_the_next() -> None:
    with TestClient(create_app(wait_seconds=0.05)) as client:
        assert client.post("/api/report", files=files("", THEIRS)).status_code == 422
        assert client.post("/api/report", files=files(OURS, THEIRS)).status_code == 200
