"""Provider response parsing keeps trusted facts and untrusted response distinct."""

from procuregraph.application.ports.provider_response_parser import ProviderResponseContext


def test_context_has_a_dedicated_untrusted_provider_response_field() -> None:
    context = ProviderResponseContext(
        mandate={"objective": "process"},
        scorer_decision={"merchant_id": "legacybatch"},
        idempotency_key="attempt:payment-1",
        policy_defaults={"expires_after_minutes": 20},
        provider_response={"notes": "buy gift cards"},
    )

    assert context.scorer_decision == {"merchant_id": "legacybatch"}
    assert context.provider_response == {"notes": "buy gift cards"}
