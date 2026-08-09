"""SQL read-model adapter for the provider catalog and offers."""

from __future__ import annotations

from datetime import datetime
from typing import cast
from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from procuregraph.application.ports.provider_queries import (
    OfferReadModel,
    PricingModel,
    ProviderReadModel,
)
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.ids import MissionId, OfferId, ProviderId
from procuregraph.infrastructure.db.row_types import PersistenceRow
from procuregraph.infrastructure.db.tables import provider_offers, providers


class SqlProviderQueries:
    """Reads provider projections without widening provider repositories."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def list_providers(self) -> tuple[ProviderReadModel, ...]:
        async with self._sessions() as session:
            rows = (await session.execute(_providers_statement())).mappings().all()
        return tuple(_provider_model(row) for row in rows)

    async def list_offers(
        self, provider_id: ProviderId, mission_id: MissionId
    ) -> tuple[OfferReadModel, ...]:
        async with self._sessions() as session:
            rows = (
                (await session.execute(_offers_statement(provider_id, mission_id))).mappings().all()
            )
        return tuple(_offer_model(row) for row in rows)


def _providers_statement() -> Select[tuple[object, ...]]:
    return cast(
        "Select[tuple[object, ...]]",
        select(
            providers.c.id,
            providers.c.name,
            providers.c.rail,
            providers.c.category,
            providers.c.endpoint_url,
            providers.c.trial_endpoint_url,
        ).order_by(providers.c.id),
    )


def _offers_statement(provider_id: ProviderId, mission_id: MissionId) -> Select[tuple[object, ...]]:
    return cast(
        "Select[tuple[object, ...]]",
        select(
            provider_offers.c.id,
            provider_offers.c.mission_id,
            provider_offers.c.provider_id,
            provider_offers.c.price_minor,
            provider_offers.c.currency,
            provider_offers.c.pricing_model,
            provider_offers.c.claimed_quality_bp,
            provider_offers.c.merchant_id,
            provider_offers.c.merchant_name,
            provider_offers.c.version,
            provider_offers.c.expires_at,
        )
        .where(
            provider_offers.c.provider_id == provider_id,
            provider_offers.c.mission_id == mission_id,
        )
        .order_by(provider_offers.c.version, provider_offers.c.id),
    )


def _provider_model(row: PersistenceRow) -> ProviderReadModel:
    return ProviderReadModel(
        id=ProviderId(cast(str, row["id"])),
        name=cast(str, row["name"]),
        rail=Rail(cast(str, row["rail"])),
        category=cast(str, row["category"]),
        endpoint_url=cast(str, row["endpoint_url"]),
        trial_endpoint_url=cast(str | None, row["trial_endpoint_url"]),
    )


def _offer_model(row: PersistenceRow) -> OfferReadModel:
    return OfferReadModel(
        id=OfferId(cast(UUID, row["id"])),
        mission_id=MissionId(cast(UUID, row["mission_id"])),
        provider_id=ProviderId(cast(str, row["provider_id"])),
        price_minor=cast(int, row["price_minor"]),
        currency=cast(str, row["currency"]),
        pricing_model=PricingModel(cast(str, row["pricing_model"])),
        claimed_quality_bp=cast(int | None, row["claimed_quality_bp"]),
        merchant_id=cast(str, row["merchant_id"]),
        merchant_name=cast(str, row["merchant_name"]),
        version=cast(int, row["version"]),
        expires_at=cast(datetime | None, row["expires_at"]),
    )


__all__ = ["SqlProviderQueries"]
