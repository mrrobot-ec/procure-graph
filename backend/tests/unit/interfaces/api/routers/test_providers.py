"""Provider catalog and mission-offer HTTP queries."""

from datetime import UTC, datetime
from uuid import UUID

from procuregraph.application.ports.provider_queries import (
    OfferReadModel,
    PricingModel,
    ProviderReadModel,
)
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.ids import MissionId, OfferId, ProviderId
from procuregraph.interfaces.api.routers.providers import router

from .conftest import client_for

MISSION = UUID("11111111-1111-4111-8111-111111111111")


class FakeProviders:
    async def list_providers(self):
        return (
            ProviderReadModel(
                ProviderId("exact-flow"),
                "ExactFlow",
                Rail.X402,
                "software",
                "https://provider.test",
            ),
        )

    async def list_offers(self, provider_id, mission_id):
        return (
            OfferReadModel(
                OfferId(UUID("22222222-2222-4222-8222-222222222222")),
                MissionId(mission_id),
                ProviderId(provider_id),
                1_800,
                "USD",
                PricingModel.PER_UNIT,
                9_200,
                "merchant-exact",
                "ExactFlow",
                1,
                datetime(2026, 8, 9, tzinfo=UTC),
            ),
        )


async def test_provider_list_and_offers_preserve_integer_units() -> None:
    client = client_for(router, provider_queries=FakeProviders())
    async with client:
        providers = await client.get("/providers")
        offers = await client.get(
            "/providers/exact-flow/offers", params={"mission_id": str(MISSION)}
        )
    assert providers.json()["providers"][0]["rail"] == "x402"
    assert offers.json()["offers"][0]["price_minor"] == 1_800
    assert offers.json()["offers"][0]["claimed_quality_bp"] == 9_200


async def test_offers_require_a_valid_mission_and_services() -> None:
    client = client_for(router, provider_queries=FakeProviders())
    missing_client = client_for(router)
    async with client:
        invalid = await client.get("/providers/exact-flow/offers")
    async with missing_client:
        unavailable = await missing_client.get("/providers")
    assert invalid.status_code == 422
    assert unavailable.status_code == 503
