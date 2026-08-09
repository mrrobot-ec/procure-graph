"""Provider offer persistence record."""

from __future__ import annotations

from dataclasses import dataclass

from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.ids import MissionId, OfferId, ProviderId
from procuregraph.domain.shared.money import Money
from procuregraph.domain.shared.quality import BasisPoints


@dataclass(frozen=True)
class ProviderOffer:
    id: OfferId
    mission_id: MissionId
    provider_id: ProviderId
    merchant_id: str
    merchant_name: str
    category: str
    rail: Rail
    price: Money
    audition_price: Money
    claimed_quality: BasisPoints
    endpoint_url: str
    trial_endpoint_url: str | None = None
    recurring_terms: bool = False
