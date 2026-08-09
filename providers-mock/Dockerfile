# syntax=docker/dockerfile:1.7

FROM ghcr.io/astral-sh/uv:0.8.15 AS uv

FROM python:3.12.12-slim-bookworm AS builder

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy
WORKDIR /app

COPY --from=uv /uv /uvx /bin/
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.12.12-slim-bookworm AS runtime

ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PROVIDERS_MOCK_FIXTURES_DIR=/app/fixtures
WORKDIR /app

RUN groupadd --gid 10002 providersmock \
    && useradd --uid 10002 --gid providersmock --no-create-home --shell /usr/sbin/nologin providersmock

COPY --from=builder --chown=providersmock:providersmock /app/.venv /app/.venv
COPY --chown=providersmock:providersmock fixtures ./fixtures
COPY --chmod=755 --chown=providersmock:providersmock migrations/entrypoint.sh /app/entrypoint.sh

USER providersmock
EXPOSE 8001

ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["uvicorn", "--factory", "providers_mock.app:create_app", "--host", "0.0.0.0", "--port", "8001"]
