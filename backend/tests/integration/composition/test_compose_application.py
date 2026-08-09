"""compose_application against a real database: it boots, binds, and unwinds.

The unit suite proves the WIRING (`build_container` does no IO). This proves the
LIFECYCLE: the checkpointer opens, the broadcaster starts, every router
dependency is installed on the live app, and `close()` unwinds all of it. That
is the part wave-3 finding 5 was missing, and it cannot be faked.
"""

from __future__ import annotations

from typing import Final

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from prometheus_client import CollectorRegistry
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from procuregraph.composition import _STATE_SERVICES, Settings, compose_application
from procuregraph.infrastructure.llm.metrics import PromptMetrics
from procuregraph.interfaces.api.app import create_app

_LANGGRAPH_SCHEMA: Final = "langgraph"


def _metrics() -> PromptMetrics:
    """A private registry per composition: Prometheus forbids duplicate series."""
    return PromptMetrics(CollectorRegistry())


def _no_telemetry(app: object, engine: object, config: object) -> object:
    """Never install the GLOBAL tracer provider from here.

    OpenTelemetry's provider is process-global and set-once; booting real
    telemetry in this suite silently changes what the trace-correlation probe
    observes later in the same run.
    """
    del app, engine, config
    return None


@pytest.fixture
async def composed_settings(migrated_database: str) -> Settings:
    """Point every rung at MOCK and the checkpointer at the migrated database."""
    engine = create_async_engine(migrated_database)
    async with engine.begin() as connection:
        await connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{_LANGGRAPH_SCHEMA}"'))
    await engine.dispose()
    plain = migrated_database.replace("postgresql+psycopg://", "postgresql://", 1)
    return Settings.from_mapping(
        {
            "DATABASE_URL": migrated_database,
            "LANGGRAPH_DATABASE_URL": plain,
            "EVENTS_POLL_INTERVAL_MS": "60000",
            "API_AUTH_SECRET": "integration-api-secret",
        }
    )


async def test_the_composed_app_binds_every_dependency_and_closes_cleanly(
    composed_settings: Settings,
) -> None:
    app = create_app()
    resources = await compose_application(app, composed_settings, _no_telemetry, _metrics())  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
    try:
        for name in _STATE_SERVICES:
            assert getattr(app.state, name, None) is not None, f"{name} is not bound"
        assert app.state.event_stream is not None
    finally:
        await resources.close()


async def test_no_route_family_answers_503_on_the_composed_app(
    composed_settings: Settings,
) -> None:
    """The headline exit criterion, against real adapters and a real database."""
    app = create_app()
    resources = await compose_application(app, composed_settings, _no_telemetry, _metrics())  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    try:
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            for method, path in (
                ("GET", "/healthz"),
                ("GET", "/providers"),
                ("GET", "/agents"),
                ("GET", "/missions/00000000-0000-0000-0000-0000000000ff"),
                ("GET", "/ledger/missions/00000000-0000-0000-0000-0000000000ff/events"),
                ("GET", "/agents/00000000-0000-0000-0000-0000000000ff/prompt-versions"),
            ):
                response = await client.request(method, path)
                assert response.status_code != 503, f"{method} {path}: {response.text}"
    finally:
        await resources.close()


async def test_the_sse_route_is_mounted_by_composition(composed_settings: Settings) -> None:
    """`/missions/{id}/events` 404'd before composition mounted the SSE router."""
    app = create_app()
    resources = await compose_application(app, composed_settings, _no_telemetry, _metrics())  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
    try:
        # 404 was the wave-3 symptom: the SSE router was never mounted at all.
        # The generated spec is the contract the frontend consumes, so assert there.
        paths = set(app.openapi()["paths"])
        assert "/missions/{mission_id}/events" in paths, sorted(paths)
        assert "/mock-rain/authorize" in paths, sorted(paths)
    finally:
        await resources.close()


async def test_telemetry_failure_never_blocks_the_boot(composed_settings: Settings) -> None:
    """Observability is not correctness: a dead collector must not boot-loop."""

    def exploding_bootstrap(app: FastAPI, engine: object, config: object) -> object:
        del app, engine, config
        raise ConnectionError("collector unavailable")

    app = create_app()
    resources = await compose_application(app, composed_settings, exploding_bootstrap, _metrics())  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
    try:
        assert app.state.mission_creator is not None
    finally:
        await resources.close()
