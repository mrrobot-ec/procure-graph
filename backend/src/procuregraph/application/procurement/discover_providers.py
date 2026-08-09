"""discover_providers: normalize provider docs into priced, typed offers."""

from __future__ import annotations

from dataclasses import dataclass

from procuregraph.application.ports.offers import ProviderOffer
from procuregraph.application.ports.provider_doc_normalizer import (
    ProviderCandidate,
    ProviderDocNormalizerPort,
    ProviderIdentityRejection,
)
from procuregraph.application.ports.unit_of_work import UnitOfWorkFactory
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.id_generator import IdGenerator
from procuregraph.domain.shared.ids import MissionId, OfferId, ProviderId
from procuregraph.domain.shared.money import USD, Money
from procuregraph.domain.shared.quality import BasisPoints


@dataclass(frozen=True)
class DiscoverProvidersCommand:
    mission_id: MissionId
    docs: tuple[str, ...]


@dataclass(frozen=True)
class OfferSummary:
    """The per-offer facts downstream planners need without reading repositories."""

    offer_id: OfferId
    provider_id: ProviderId
    rail: Rail
    endpoint_url: str
    trial_endpoint_url: str | None
    price_minor: int


@dataclass(frozen=True)
class DiscoverProvidersResult:
    mission_id: MissionId
    offer_ids: tuple[OfferId, ...]
    offers: tuple[OfferSummary, ...] = ()
    replayed: bool = False


def _summary(offer: ProviderOffer) -> OfferSummary:
    return OfferSummary(
        offer_id=offer.id,
        provider_id=offer.provider_id,
        rail=offer.rail,
        endpoint_url=offer.endpoint_url,
        trial_endpoint_url=offer.trial_endpoint_url,
        price_minor=offer.price.amount_minor,
    )


@dataclass(frozen=True)
class DiscoverProviders:
    """Turn raw provider docs into offer rows; replaying is a no-op."""

    uow: UnitOfWorkFactory
    normalizer: ProviderDocNormalizerPort
    ids: IdGenerator
    clock: Clock

    async def execute(self, command: DiscoverProvidersCommand) -> DiscoverProvidersResult:
        async with self.uow() as uow:
            existing = await uow.offers.for_mission(command.mission_id)
            if existing:
                return DiscoverProvidersResult(
                    mission_id=command.mission_id,
                    offer_ids=tuple(offer.id for offer in existing),
                    offers=tuple(_summary(offer) for offer in existing),
                    replayed=True,
                )
            normalized = await self.normalizer.normalize(command.docs)
            offer_ids: list[OfferId] = []
            summaries: list[OfferSummary] = []
            created: list[tuple[ProviderOffer, ProviderCandidate]] = []
            rejected: list[ProviderIdentityRejection] = []
            for candidate in normalized:
                if isinstance(candidate, ProviderIdentityRejection):
                    rejected.append(candidate)
                    continue
                offer = ProviderOffer(
                    id=OfferId(self.ids.new_id()),
                    mission_id=command.mission_id,
                    provider_id=ProviderId(candidate.provider_id),
                    merchant_id=candidate.merchant_id,
                    merchant_name=candidate.merchant_name,
                    category=candidate.category,
                    rail=candidate.rail,
                    price=Money(candidate.price_minor, USD),
                    audition_price=Money(candidate.audition_price_minor, USD),
                    claimed_quality=BasisPoints(candidate.claimed_quality_bp),
                    endpoint_url=candidate.endpoint_url,
                    trial_endpoint_url=candidate.trial_endpoint_url,
                    recurring_terms=candidate.recurring_terms,
                )
                await uow.offers.add(offer)
                offer_ids.append(offer.id)
                summaries.append(_summary(offer))
                created.append((offer, candidate))
            now = self.clock.now()
            await uow.ledger_head.append(
                command.mission_id,
                EventDraft(
                    event_type="discovery.started",
                    occurred_at=now,
                    payload={"category": created[0][0].category if created else ""},
                ),
            )
            for rejection in rejected:
                await uow.ledger_head.append(
                    command.mission_id,
                    EventDraft(
                        event_type="security.incident",
                        occurred_at=now,
                        payload={
                            "incident_type": "provider_identity_mismatch",
                            "provider_id": rejection.provider_id,
                            "source": "trusted_catalog",
                            "rejected": True,
                            "mismatches": [
                                {
                                    "field": mismatch.field,
                                    "observed": mismatch.observed,
                                    "trusted": mismatch.trusted,
                                }
                                for mismatch in rejection.mismatches
                            ],
                        },
                    ),
                )
            # One public row per provider: the UI renders a card per discovery, and
            # a single id-list row cannot carry each provider's name/price/rail.
            for offer, candidate in created:
                if candidate.money_normalizations:
                    await uow.ledger_head.append(
                        command.mission_id,
                        EventDraft(
                            event_type="discovery.money_normalized",
                            occurred_at=now,
                            payload={
                                "provider_id": str(offer.provider_id),
                                "source": "trusted_catalog",
                                "corrections": [
                                    {
                                        "field": correction.field,
                                        "observed_minor": correction.observed_minor,
                                        "trusted_minor": correction.trusted_minor,
                                    }
                                    for correction in candidate.money_normalizations
                                ],
                            },
                        ),
                    )
                await uow.ledger_head.append(
                    command.mission_id,
                    EventDraft(
                        event_type="discovery.provider_found",
                        occurred_at=now,
                        payload={
                            "provider_id": str(offer.provider_id),
                            "name": offer.merchant_name,
                            "offer_price_minor": offer.price.amount_minor,
                            "rail": str(offer.rail),
                        },
                    ),
                )
            await uow.commit()
        return DiscoverProvidersResult(
            mission_id=command.mission_id,
            offer_ids=tuple(offer_ids),
            offers=tuple(summaries),
        )
