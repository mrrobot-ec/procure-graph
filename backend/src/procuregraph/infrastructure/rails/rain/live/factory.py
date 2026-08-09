"""Composition-ready factory for the four live Rain application ports."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from procuregraph.application.ports.card_issuance import CardIssuancePort
from procuregraph.application.ports.card_lifecycle import CardLifecyclePort
from procuregraph.application.ports.card_rollback import CardRollbackPort
from procuregraph.application.ports.card_transactions_query import CardTransactionsQueryPort
from procuregraph.application.ports.rain_webhook_verifier import RainWebhookVerifierPort
from procuregraph.infrastructure.rails.rain.live.card_adapter import (
    LiveRainCardAdapter,
    LiveRainScopedRollbackAdapter,
    LiveRainUnsupportedRollbackAdapter,
)
from procuregraph.infrastructure.rails.rain.live.client import RainApiClient
from procuregraph.infrastructure.rails.rain.live.config import RainLiveConfig
from procuregraph.infrastructure.rails.rain.live.mapper import LiveRainMapper
from procuregraph.infrastructure.rails.rain.live.prepared_issuance import (
    InMemoryPreparedRainIssuanceStore,
    SessionScopedPreparedRainIssuanceStore,
)
from procuregraph.infrastructure.rails.rain.live.session_id import RainSessionIdGenerator
from procuregraph.infrastructure.rails.rain.live.simulator import LiveRainSandboxSimulator
from procuregraph.infrastructure.rails.rain.live.webhook_verifier import (
    LiveRainWebhookVerifier,
)
from procuregraph.infrastructure.rails.rain.merchant_adapter import MerchantProfile


class LiveRainSettings(Protocol):
    """The settings fields the live Rain factory consumes without a composition import."""

    @property
    def environ(self) -> Mapping[str, str]: ...

    @property
    def mock_rain_enabled(self) -> bool: ...

    @property
    def payload_secret(self) -> bytes: ...


@dataclass(frozen=True, slots=True)
class LiveRainPorts:
    """The mock-equivalent port set plus an owned-client shutdown hook."""

    card_issuance: CardIssuancePort
    card_lifecycle: CardLifecyclePort
    card_transactions: CardTransactionsQueryPort
    webhook_verifier: RainWebhookVerifierPort
    adapter: LiveRainCardAdapter
    client: RainApiClient
    config: RainLiveConfig
    simulator: LiveRainSandboxSimulator
    compensation_lifecycle: CardLifecyclePort
    card_rollback: CardRollbackPort

    async def aclose(self) -> None:
        """Close the HTTP connection pool during application shutdown."""
        await self.client.aclose()


def build_live_rain(
    settings: LiveRainSettings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    merchants: Mapping[str, MerchantProfile] | None = None,
    session_ids: RainSessionIdGenerator | None = None,
    sessions: async_sessionmaker[AsyncSession] | None = None,
) -> LiveRainPorts:
    """Validate live settings and construct all four substitutable Rain ports."""
    config = RainLiveConfig.from_mapping(settings.environ, live_mode=not settings.mock_rain_enabled)
    if settings.mock_rain_enabled:
        raise ValueError("build_live_rain requires MOCK_RAIN_ENABLED=0")
    client = RainApiClient(config, transport)
    mapper = LiveRainMapper(config, merchants)
    if config.scoped_sandbox_mode and session_ids is None:
        session_ids = RainSessionIdGenerator.from_path(config.sessionid_public_key_path)
    issuance_store = (
        SessionScopedPreparedRainIssuanceStore(
            sessions,
            getattr(settings, "payload_secret", b"rain-live-adapter-test-only"),
        )
        if sessions is not None
        else InMemoryPreparedRainIssuanceStore()
    )
    adapter = LiveRainCardAdapter(client, mapper, session_ids, issuance_store)
    simulator = LiveRainSandboxSimulator(client, mapper)
    rollback: CardRollbackPort = (
        LiveRainScopedRollbackAdapter(adapter, simulator)
        if config.scoped_sandbox_mode
        else LiveRainUnsupportedRollbackAdapter(adapter)
    )
    verifier = LiveRainWebhookVerifier(config, mapper)
    return LiveRainPorts(
        adapter,
        adapter,
        adapter,
        verifier,
        adapter,
        client,
        config,
        simulator,
        adapter,
        rollback,
    )


__all__ = ["LiveRainPorts", "build_live_rain"]
