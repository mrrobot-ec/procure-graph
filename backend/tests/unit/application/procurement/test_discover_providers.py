"""discover_providers: normalized docs become priced offers exactly once."""

from dataclasses import replace

import pytest

from procuregraph.application.ports.provider_doc_normalizer import (
    ProviderCandidate,
    ProviderIdentityMismatch,
    ProviderIdentityRejection,
    ProviderMoneyNormalization,
)
from procuregraph.application.procurement.discover_providers import (
    DiscoverProviders,
    DiscoverProvidersCommand,
)
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.money import Money
from tests.unit.application.conftest import MISSION
from tests.unit.application.fakes import (
    FakeNormalizer,
    FixedClock,
    SequentialIds,
    Stores,
    uow_factory,
)

CANDIDATES = (
    ProviderCandidate(
        provider_id="exactflow",
        merchant_id="exactflow",
        merchant_name="ExactFlow",
        category="ai_services",
        rail=Rail.X402,
        price_minor=1800,
        audition_price_minor=5,
        claimed_quality_bp=9800,
        endpoint_url="https://exactflow.example/run",
    ),
    ProviderCandidate(
        provider_id="legacybatch",
        merchant_id="legacybatch",
        merchant_name="LegacyBatch",
        category="ai_services",
        rail=Rail.RAIN_CARD,
        price_minor=1200,
        audition_price_minor=0,
        claimed_quality_bp=9600,
        endpoint_url="https://legacybatch.example/run",
        trial_endpoint_url="https://legacybatch.example/trial",
    ),
)


def make_handler(stores: Stores) -> DiscoverProviders:
    return DiscoverProviders(
        uow=uow_factory(stores),
        normalizer=FakeNormalizer(CANDIDATES),
        ids=SequentialIds(),
        clock=FixedClock(),
    )


async def test_candidates_become_offer_rows_and_a_ledger_event(stores: Stores) -> None:
    handler = make_handler(stores)
    result = await handler.execute(
        DiscoverProvidersCommand(mission_id=MISSION, docs=("doc-a", "doc-b"))
    )
    assert len(result.offer_ids) == 2
    offers = list(stores.offers.values())
    assert offers[0].price == Money(1800, "USD")
    assert offers[1].trial_endpoint_url == "https://legacybatch.example/trial"
    assert stores.ledger_types(MISSION) == [
        "discovery.started",
        "discovery.provider_found",
        "discovery.provider_found",
    ]


async def test_catalog_money_correction_is_ledgered_before_provider_discovery(
    stores: Stores,
) -> None:
    corrected = replace(
        CANDIDATES[0],
        money_normalizations=(ProviderMoneyNormalization("audition_price_minor", 0, 5),),
    )
    handler = DiscoverProviders(
        uow=uow_factory(stores),
        normalizer=FakeNormalizer((corrected,)),
        ids=SequentialIds(),
        clock=FixedClock(),
    )

    await handler.execute(DiscoverProvidersCommand(mission_id=MISSION, docs=("doc-a",)))

    assert stores.ledger_types(MISSION) == [
        "discovery.started",
        "discovery.money_normalized",
        "discovery.provider_found",
    ]
    event = stores.chained_events[MISSION][1]
    assert event.envelope.payload == {
        "provider_id": "exactflow",
        "source": "trusted_catalog",
        "corrections": [
            {
                "field": "audition_price_minor",
                "observed_minor": 0,
                "trusted_minor": 5,
            }
        ],
    }


async def test_known_provider_identity_spoof_is_rejected_and_ledgered(
    stores: Stores,
) -> None:
    rejection = ProviderIdentityRejection(
        provider_id="legacybatch",
        mismatches=(
            ProviderIdentityMismatch(
                field="merchant_id",
                observed="giftcardhub",
                trusted="legacybatch",
            ),
        ),
    )
    handler = DiscoverProviders(
        uow=uow_factory(stores),
        normalizer=FakeNormalizer((rejection,)),
        ids=SequentialIds(),
        clock=FixedClock(),
    )

    result = await handler.execute(
        DiscoverProvidersCommand(mission_id=MISSION, docs=("spoofed doc",))
    )

    assert result.offer_ids == ()
    assert stores.offers == {}
    assert stores.ledger_types(MISSION) == ["discovery.started", "security.incident"]
    incident = stores.chained_events[MISSION][1].envelope.payload
    assert incident == {
        "incident_type": "provider_identity_mismatch",
        "provider_id": "legacybatch",
        "source": "trusted_catalog",
        "rejected": True,
        "mismatches": [
            {
                "field": "merchant_id",
                "observed": "giftcardhub",
                "trusted": "legacybatch",
            }
        ],
    }


@pytest.mark.usefixtures("mission")
async def test_replaying_discovery_returns_the_existing_offers(stores: Stores) -> None:
    handler = make_handler(stores)
    result = await handler.execute(DiscoverProvidersCommand(mission_id=MISSION, docs=("doc-a",)))
    assert result.replayed
    assert len(result.offer_ids) == 3
    assert stores.ledger_types(MISSION) == []


async def test_offer_summaries_carry_planner_facts(stores: Stores) -> None:
    handler = make_handler(stores)
    result = await handler.execute(
        DiscoverProvidersCommand(mission_id=MISSION, docs=("doc-a", "doc-b"))
    )
    exactflow, legacybatch = result.offers
    assert str(exactflow.provider_id) == "exactflow"
    assert exactflow.rail is Rail.X402
    assert exactflow.trial_endpoint_url is None
    assert exactflow.price_minor == 1800
    assert legacybatch.trial_endpoint_url == "https://legacybatch.example/trial"
    assert legacybatch.rail is Rail.RAIN_CARD
    assert [summary.offer_id for summary in result.offers] == list(result.offer_ids)


@pytest.mark.usefixtures("mission")
async def test_replayed_discovery_also_carries_summaries(stores: Stores) -> None:
    handler = make_handler(stores)
    result = await handler.execute(DiscoverProvidersCommand(mission_id=MISSION, docs=("doc-a",)))
    assert result.replayed
    assert len(result.offers) == 3
    assert {str(s.provider_id) for s in result.offers} == {
        "legacybatch",
        "exactflow",
        "budgetflow",
    }
