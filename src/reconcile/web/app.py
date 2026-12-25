"""Upload two files, get a report as a page or as JSON. Nothing uploaded is kept.

uvicorn --factory reconcile.web.app:create_app
"""

import io
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from threading import Lock
from typing import Annotated, BinaryIO, cast

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.exceptions import HTTPException

from reconcile.csv_input import read_records
from reconcile.matching import Report, reconcile
from reconcile.report import as_json, parse_window
from reconcile.web.limits import LimitBody, PrivateHeaders
from reconcile.web.page import render

MEGABYTE = 1_000_000

HERE = Path(__file__).parent
# In the installed package the examples are next to this file. In the repository they are at the top.
EXAMPLES = next(path for path in (HERE / "examples", HERE.parents[2] / "examples") if path.is_dir())

Upload = Annotated[UploadFile, File()]
Window = Annotated[str, Form()]


class InputError(ValueError):
    """The person who sent the files can fix this."""


def create_app(max_bytes: int = 5 * MEGABYTE, wait_seconds: float = 10) -> FastAPI:
    """The defaults suit a server with 512 MB: the worst 5 MB of rows need about 250 MB."""
    # The interactive docs load scripts from elsewhere, which the security headers forbid.
    app = FastAPI(title="Reconcile", docs_url=None, redoc_url=None)
    app.add_middleware(LimitBody, max_bytes=max_bytes)
    app.add_middleware(PrivateHeaders)
    one_at_a_time = Lock()

    def compare[T](ours: UploadFile, theirs: UploadFile, window: str, present: Callable[[Report], T]) -> T:
        # Presenting is included, because the report is as large as the files.
        if not one_at_a_time.acquire(timeout=wait_seconds):
            raise HTTPException(503, "Another comparison is still running. Try again in a moment.")
        try:
            try:
                report = compare_files(ours.file, theirs.file, parse_window(window))
            except ValueError as error:
                raise InputError(str(error)) from error
            return present(report)
        finally:
            one_at_a_time.release()

    @app.get("/", response_class=HTMLResponse)
    def form() -> HTMLResponse:
        return HTMLResponse(render(max_bytes, report=compare_examples(), front=True))

    @app.post("/report", response_class=HTMLResponse)
    def report_page(ours: Upload, theirs: Upload, window: Window = "1d") -> HTMLResponse:
        return compare(
            ours,
            theirs,
            window,
            lambda report: HTMLResponse(render(max_bytes, report=report, window=window)),
        )

    @app.post("/api/report")
    def report_json(ours: Upload, theirs: Upload, window: Window = "1d") -> JSONResponse:
        return compare(ours, theirs, window, lambda report: JSONResponse(as_json(report)))

    @app.get("/example", response_class=HTMLResponse)
    def example() -> HTMLResponse:
        return HTMLResponse(render(max_bytes, report=compare_examples(), example=True))

    @app.get("/example/ours.csv")
    def example_ours() -> FileResponse:
        return FileResponse(EXAMPLES / "ours.csv", media_type="text/csv")

    @app.get("/example/theirs.csv")
    def example_theirs() -> FileResponse:
        return FileResponse(EXAMPLES / "theirs.csv", media_type="text/csv")

    @app.get("/style.css")
    def style() -> FileResponse:
        return FileResponse(HERE / "style.css", media_type="text/css")

    @app.get("/grenze.woff2")
    def font() -> FileResponse:
        return FileResponse(HERE / "grenze.woff2", media_type="font/woff2")

    @app.get("/icon.svg")
    def icon() -> FileResponse:
        return FileResponse(HERE / "icon.svg", media_type="image/svg+xml")

    @app.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    def problem(request: Request, status: int, message: str) -> Response:
        if request.url.path.startswith("/api/"):
            return JSONResponse({"error": message}, status)
        return HTMLResponse(render(max_bytes, error=message), status)

    @app.exception_handler(InputError)
    def cannot_use(request: Request, error: InputError) -> Response:
        return problem(request, 422, str(error))

    @app.exception_handler(RequestValidationError)
    def incomplete(request: Request, error: RequestValidationError) -> Response:
        return problem(request, 422, "Choose both files. They are sent as the form fields ours and theirs.")

    @app.exception_handler(HTTPException)
    def refused(request: Request, error: HTTPException) -> Response:
        return problem(request, error.status_code, str(error.detail))

    return app


def compare_examples() -> Report:
    with open(EXAMPLES / "ours.csv", "rb") as ours, open(EXAMPLES / "theirs.csv", "rb") as theirs:
        return compare_files(ours, theirs, timedelta(days=1))


def compare_files(ours: BinaryIO, theirs: BinaryIO, window: timedelta) -> Report:
    sides = []
    for file, name in ((ours, "ours"), (theirs, "theirs")):
        text = io.TextIOWrapper(cast("io.BufferedReader", file), encoding="utf-8", newline="")
        try:
            sides.append(read_records(text, name))
        finally:
            text.detach()  # leaves closing the file to its owner
    return reconcile(*sides, window=window)
