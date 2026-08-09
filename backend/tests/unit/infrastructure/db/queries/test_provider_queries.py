from datetime import UTC, datetime
from uuid import uuid4

from procuregraph.application.ports.provider_queries import PricingModel
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.ids import MissionId, ProviderId
from procuregraph.infrastructure.db.queries.provider_queries import SqlProviderQueries

from .conftest import FakeSession, FakeSessions


async def test_catalog_and_offer_rows_map_to_closed_types() -> None:
    mission_id = uuid4()
    offer_id = uuid4()
    expires_at = datetime(2026, 8, 5, tzinfo=UTC)
    session = FakeSession(
        results=[
            [
                {
                    "id": "provider-a",
                    "name": "Provider A",
                    "rail": "x402",
                    "category": "inference",
                    "endpoint_url": "https://provider.test",
                    "trial_endpoint_url": None,
                }
            ],
            [
                {
                    "id": offer_id,
                    "mission_id": mission_id,
                    "provider_id": "provider-a",
                    "price_minor": 97,
                    "currency": "USD",
                    "pricing_model": "flat_bundle",
                    "claimed_quality_bp": 9200,
                    "merchant_id": "merchant-a",
                    "merchant_name": "Provider A",
                    "version": 2,
                    "expires_at": expires_at,
                }
            ],
        ]
    )
    adapter = SqlProviderQueries(FakeSessions(session))

    provider = (await adapter.list_providers())[0]
    offer = (await adapter.list_offers(ProviderId("provider-a"), MissionId(mission_id)))[0]

    assert provider.rail is Rail.X402
    assert provider.trial_endpoint_url is None
    assert offer.pricing_model is PricingModel.FLAT_BUNDLE
    assert (offer.price_minor, offer.claimed_quality_bp, offer.expires_at) == (97, 9200, expires_at)
    assert all("ORDER BY" in str(statement) for statement in session.statements)
