"""The HTTP boundary: health, lifespan ownership, and settings at the edge."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from procuregraph.api import app as deployed_app
from procuregraph.composition import Settings
from procuregraph.infrastructure.telemetry.config import TelemetryConfig
from procuregraph.interfaces.api.app import create_app


async def test_app_factory_exposes_health_check() -> None:
    application = create_app()

    async with AsyncClient(
        transport=ASGITransport(app=application),
        base_url="http://testserver",
    ) as client:
        response = await client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert deployed_app.title == "ProcureGraph API"


async def test_uncomposed_app_lifespan_is_a_no_op() -> None:
    application = create_app()

    async with application.router.lifespan_context(application):
        assert application.title == "ProcureGraph API"


async def test_composition_root_requires_a_settings_factory() -> None:
    async def composition_root(_application: FastAPI, _settings: object) -> object:
        raise AssertionError("composition must not run without settings")

    application = create_app(composition_root)

    with pytest.raises(RuntimeError, match="settings factory"):
        async with application.router.lifespan_context(application):
            pass


async def test_lifespan_composes_and_closes_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://app@db/procuregraph")
    monkeypatch.setenv("API_AUTH_SECRET", "test-api-secret")
    observed: list[tuple[FastAPI, Settings]] = []

    class _Resources:
        closed = False

        async def close(self) -> None:
            self.closed = True

    resources = _Resources()

    async def composition_root(application: FastAPI, settings: Settings) -> _Resources:
        observed.append((application, settings))
        return resources

    application = create_app(composition_root, Settings.from_env)

    async with application.router.lifespan_context(application):
        assert resources.closed is False

    assert resources.closed is True
    assert observed == [(application, Settings.from_env())]


def test_settings_are_built_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://app@db/procuregraph")
    monkeypatch.setenv("OTEL_SERVICE_NAME", "test-api")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "public")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "secret")
    monkeypatch.setenv("API_AUTH_SECRET", "test-api-secret")

    settings = Settings.from_env()

    assert settings.database_url == "postgresql+psycopg://app@db/procuregraph"
    assert settings.telemetry == TelemetryConfig(
        service_name="test-api",
        excluded_urls="metrics,healthz",
        langfuse_enabled=True,
    )
    # The LangGraph checkpointer defaults to the SAME database, driver marker
    # stripped, so a deployment cannot silently checkpoint somewhere else.
    assert settings.langgraph_database_url == "postgresql://app@db/procuregraph"
