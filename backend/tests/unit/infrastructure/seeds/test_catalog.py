"""The catalog pins the product-spec §4 table and the scoring-policy reference."""

from procuregraph.infrastructure.seeds.catalog import (
    OFFER_FACTS,
    PROVIDERS,
    SCORING_POLICY_CONFIG,
    scoring_policy,
)


def by_provider(provider_id: str) -> dict[str, object]:
    fact = next(fact for fact in OFFER_FACTS if fact.provider_id == provider_id)
    return {
        "price_minor": fact.price_minor,
        "claimed_quality_bp": fact.claimed_quality_bp,
        "audition_price_minor": fact.audition_price_minor,
    }


def test_the_three_locked_providers_and_their_rails() -> None:
    assert [(p.provider_id, p.rail) for p in PROVIDERS] == [
        ("exactflow", "x402"),
        ("budgetflow", "x402"),
        ("legacybatch", "rain_card"),
    ]
    assert all(p.category == "ai_services" for p in PROVIDERS)


def test_only_legacybatch_offers_a_trial_endpoint() -> None:
    trials = {p.provider_id: p.trial_endpoint({}) for p in PROVIDERS}
    assert trials["exactflow"] is None
    assert trials["budgetflow"] is None
    assert trials["legacybatch"] == "http://localhost:8001/providers/legacybatch/trial"


def test_endpoints_resolve_from_env_with_mock_defaults() -> None:
    exactflow = PROVIDERS[0]
    assert exactflow.endpoint({}) == "http://localhost:8001/providers/exactflow"
    assert exactflow.endpoint({"EXACTFLOW_ENDPOINT_URL": "http://mock:9/x"}) == "http://mock:9/x"
    legacybatch = PROVIDERS[2]
    assert (
        legacybatch.trial_endpoint({"LEGACYBATCH_TRIAL_ENDPOINT_URL": "http://mock:9/t"})
        == "http://mock:9/t"
    )


def test_empty_env_values_fall_back_to_defaults() -> None:
    exactflow = PROVIDERS[0]
    assert exactflow.endpoint({"EXACTFLOW_ENDPOINT_URL": ""}) == (
        "http://localhost:8001/providers/exactflow"
    )
    legacybatch = PROVIDERS[2]
    assert legacybatch.trial_endpoint({"LEGACYBATCH_TRIAL_ENDPOINT_URL": ""}) == (
        "http://localhost:8001/providers/legacybatch/trial"
    )


def test_the_product_spec_offer_table_is_pinned_exactly() -> None:
    assert by_provider("exactflow") == {
        "price_minor": 1800,
        "claimed_quality_bp": 9800,
        "audition_price_minor": 5,
    }
    assert by_provider("budgetflow") == {
        "price_minor": 400,
        "claimed_quality_bp": 8900,
        "audition_price_minor": 2,
    }
    assert by_provider("legacybatch") == {
        "price_minor": 1200,
        "claimed_quality_bp": 9600,
        "audition_price_minor": None,
    }


def test_the_scoring_policy_reference_is_stable_and_hashed() -> None:
    first = scoring_policy()
    second = scoring_policy()
    assert first == second
    assert first.version == SCORING_POLICY_CONFIG["version"]
    assert len(first.content_hash) == 64
