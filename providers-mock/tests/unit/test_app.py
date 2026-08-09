"""Composition root: env-driven construction and route wiring."""

from dataclasses import replace
from unittest.mock import AsyncMock

import httpx
import pytest

from providers_mock.app import create_app
from providers_mock.dedup.memory import InMemoryReplayStore
from providers_mock.dedup.postgres import PostgresReplayStore
from providers_mock.settings import MissingConfigurationError


async def test_healthz(client: httpx.AsyncClient):
    response = await client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_create_app_from_env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("X402_SELLER_ADDRESS", "0xSeller")
    monkeypatch.setenv("PROVIDERS_MOCK_MEMORY", "1")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    app = create_app()
    async with app.router.lifespan_context(app):
        paths = set(app.openapi()["paths"])
    assert "/providers/exactflow/audition" in paths
    assert "/providers/budgetflow/audition" in paths
    assert "/providers/legacybatch/trial" in paths
    assert "/providers/legacybatch/checkout" in paths
    assert "/healthz" in paths
    assert isinstance(app.state.replay_store, InMemoryReplayStore)


async def test_database_url_selects_postgres_store(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("X402_SELLER_ADDRESS", "0xSeller")
    monkeypatch.setenv("DATABASE_URL", "postgresql://postgres.test/providers")
    monkeypatch.setenv("PROVIDERS_MOCK_MEMORY", "1")

    app = create_app()

    assert isinstance(app.state.replay_store, PostgresReplayStore)
    async with app.router.lifespan_context(app):
        pass


def test_app_rejects_manual_settings_without_a_replay_backend(settings) -> None:
    invalid = replace(settings, database_url=None, memory_replay_store=False)

    with pytest.raises(MissingConfigurationError, match="DATABASE_URL"):
        create_app(settings=invalid)


async def test_lifespan_leaves_injected_merchant_client_caller_owned(settings, store) -> None:
    merchant_http = AsyncMock(spec=httpx.AsyncClient)
    app = create_app(settings=settings, store=store, merchant_http=merchant_http)

    async with app.router.lifespan_context(app):
        pass

    merchant_http.aclose.assert_not_awaited()


async def test_lifespan_closes_owned_merchant_client(
    settings, store, monkeypatch: pytest.MonkeyPatch
) -> None:
    merchant_http = AsyncMock(spec=httpx.AsyncClient)
    monkeypatch.setattr("providers_mock.app.httpx.AsyncClient", lambda: merchant_http)
    app = create_app(settings=settings, store=store)

    async with app.router.lifespan_context(app):
        pass

    merchant_http.aclose.assert_awaited_once_with()
