"""ProviderQueriesPort: provider catalog and mission-offer read models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.ids import MissionId, OfferId, ProviderId


class PricingModel(StrEnum):
    """Canonical provider-offer pricing models."""

    PER_UNIT = "per_unit"
    FLAT_BUNDLE = "flat_bundle"


@dataclass(frozen=True, slots=True)
class ProviderReadModel:
    """One provider catalog entry; prices deliberately live on offers."""

    id: ProviderId
    name: str
    rail: Rail
    category: str
    endpoint_url: str
    trial_endpoint_url: str | None = None


@dataclass(frozen=True, slots=True)
class OfferReadModel:
    """One versioned, mission-specific provider offer in integer minor units."""

    id: OfferId
    mission_id: MissionId
    provider_id: ProviderId
    price_minor: int
    currency: str
    pricing_model: PricingModel
    claimed_quality_bp: int | None
    merchant_id: str
    merchant_name: str
    version: int
    expires_at: datetime | None = None


class ProviderQueriesPort(Protocol):
    """Reads provider and offer projections without exposing persistence details."""

    async def list_providers(self) -> tuple[ProviderReadModel, ...]:
        """Return every provider catalog entry."""
        ...

    async def list_offers(
        self, provider_id: ProviderId, mission_id: MissionId
    ) -> tuple[OfferReadModel, ...]:
        """Return one provider's offers for a mission."""
        ...
