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
    PROMPT_ROOT=/app/prompts \
    HIDDEN_SETS_DIR=/app/fixtures
WORKDIR /app

RUN groupadd --gid 10001 procuregraph \
    && useradd --uid 10001 --gid procuregraph --no-create-home --shell /usr/sbin/nologin procuregraph

COPY --from=builder --chown=procuregraph:procuregraph /app/.venv /app/.venv
# Prompts are data the runtime reads; installed non-editable, the source
# tree is gone and a path walk lands inside site-packages.
COPY --chown=procuregraph:procuregraph prompts ./prompts
COPY --chown=procuregraph:procuregraph fixtures ./fixtures

USER procuregraph
EXPOSE 8000

CMD ["uvicorn", "procuregraph.api:app", "--host", "0.0.0.0", "--port", "8000"]
