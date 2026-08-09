"""Composition root: the one FastAPI app hosting all three mock providers.

Run with:
    uv --directory providers-mock run uvicorn --factory providers_mock.app:create_app
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from .dedup.memory import InMemoryReplayStore
from .dedup.port import ReplayStore
from .dedup.postgres import PostgresReplayStore
from .merchant_auth import MerchantAuthSimulatorClient
from .provider_catalog import (
    BUDGETFLOW,
    BUDGETFLOW_AUDITION_PRICE_ATOMIC,
    EXACTFLOW,
    EXACTFLOW_AUDITION_PRICE_ATOMIC,
)
from .routers import build_legacybatch_router, build_x402_audition_router
from .settings import MissingConfigurationError, Settings
from .x402_gate import X402EndpointConfig, X402PaymentGate


def create_app(
    settings: Settings | None = None,
    store: ReplayStore | None = None,
    merchant_http: httpx.AsyncClient | None = None,
) -> FastAPI:
    """Build the provider app; dependencies are injectable for tests."""
    resolved = settings if settings is not None else Settings.from_env(os.environ)
    replay_store, owned_postgres = _resolve_replay_store(resolved, store)
    resolved_merchant_http = merchant_http if merchant_http is not None else httpx.AsyncClient()
    owned_merchant_http = resolved_merchant_http if merchant_http is None else None
    gates: list[X402PaymentGate] = []

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            for gate in gates:
                await gate.aclose()
            if owned_merchant_http is not None:
                await owned_merchant_http.aclose()
            if owned_postgres is not None:
                await owned_postgres.close()

    app = FastAPI(title="ProcureGraph mock providers", lifespan=lifespan)
    app.state.replay_store = replay_store

    for spec, price_atomic in (
        (EXACTFLOW, EXACTFLOW_AUDITION_PRICE_ATOMIC),
        (BUDGETFLOW, BUDGETFLOW_AUDITION_PRICE_ATOMIC),
    ):
        gate = X402PaymentGate(
            X402EndpointConfig(
                scope=f"provider:{spec.slug}:audition",
                facilitator_url=resolved.facilitator_url,
                pay_to=resolved.seller_address,
                price_atomic=price_atomic,
                description=f"{spec.display_name} paid audition (buyer's hidden sample)",
            ),
            replay_store,
        )
        gates.append(gate)
        app.include_router(
            build_x402_audition_router(spec, gate, resolved.latency_scale),
            prefix=f"/providers/{spec.slug}",
        )

    merchant_auth = MerchantAuthSimulatorClient(
        resolved.mock_rain_url,
        resolved_merchant_http,
    )
    app.include_router(
        build_legacybatch_router(merchant_auth, resolved.latency_scale, replay_store),
        prefix="/providers/legacybatch",
    )

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


def _resolve_replay_store(
    settings: Settings, injected: ReplayStore | None
) -> tuple[ReplayStore, PostgresReplayStore | None]:
    if injected is not None:
        return injected, None
    if settings.database_url is not None:
        postgres = PostgresReplayStore(settings.database_url)
        return postgres, postgres
    if settings.memory_replay_store:
        return InMemoryReplayStore(), None
    raise MissingConfigurationError(
        "DATABASE_URL is required unless PROVIDERS_MOCK_MEMORY=1 explicitly enables test memory"
    )
