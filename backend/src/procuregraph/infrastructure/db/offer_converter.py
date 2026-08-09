"""Anti-corruption conversion for provider offers and their provider facts."""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast
from uuid import UUID

from procuregraph.application.ports.records import ProviderOffer
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.ids import MissionId, OfferId, ProviderId
from procuregraph.domain.shared.money import Money
from procuregraph.domain.shared.quality import BasisPoints
from procuregraph.infrastructure.db.row_types import PersistenceRow


def from_domain(offer: ProviderOffer) -> tuple[dict[str, object], dict[str, object]]:
    provider: dict[str, object] = {
        "id": offer.provider_id,
        "name": offer.merchant_name,
        "rail": offer.rail.value,
        "category": offer.category,
        "endpoint_url": offer.endpoint_url,
        "trial_endpoint_url": offer.trial_endpoint_url,
    }
    row = {
        "id": offer.id,
        "mission_id": offer.mission_id,
        "provider_id": offer.provider_id,
        "price_minor": offer.price.amount_minor,
        "currency": offer.price.currency,
        "pricing_model": "flat_bundle",
        "claimed_quality_bp": offer.claimed_quality.value,
        "merchant_id": offer.merchant_id,
        "merchant_name": offer.merchant_name,
        "terms": {
            "audition_price_minor": offer.audition_price.amount_minor,
            "recurring_terms": offer.recurring_terms,
        },
    }
    return provider, row


def to_domain(row: PersistenceRow) -> ProviderOffer:
    terms = cast(Mapping[str, object], row["terms"])
    currency = cast(str, row["currency"])
    return ProviderOffer(
        id=OfferId(cast(UUID, row["id"])),
        mission_id=MissionId(cast(UUID, row["mission_id"])),
        provider_id=ProviderId(cast(str, row["provider_id"])),
        merchant_id=cast(str, row["merchant_id"]),
        merchant_name=cast(str, row["merchant_name"]),
        category=cast(str, row["category"]),
        rail=Rail(cast(str, row["provider_rail"])),
        price=Money(cast(int, row["price_minor"]), currency),
        audition_price=Money(cast(int, terms.get("audition_price_minor", 0)), currency),
        claimed_quality=BasisPoints(cast(int, row["claimed_quality_bp"])),
        endpoint_url=cast(str, row["endpoint_url"]),
        trial_endpoint_url=cast(str | None, row["trial_endpoint_url"]),
        recurring_terms=cast(bool, terms.get("recurring_terms", False)),
    )


__all__ = ["from_domain", "to_domain"]
