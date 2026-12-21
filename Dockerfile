# syntax=docker/dockerfile:1

FROM python:3.14-slim-trixie@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76 AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON=/usr/local/bin/python UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# The packages on their own first, so that a change to the code does not install them again.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --extra web --no-install-project
COPY README.md ./
COPY examples ./examples
COPY src ./src
RUN uv sync --locked --no-dev --extra web --no-editable

FROM python:3.14-slim-trixie@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76
COPY --from=build /app/.venv /app/.venv
RUN useradd --system --no-create-home app
USER app
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PORT=8000
EXPOSE 8000
# exec, so that the server itself receives the signal to stop.
CMD ["sh", "-c", "exec uvicorn --factory reconcile.web.app:create_app --host 0.0.0.0 --port $PORT --no-server-header"]
