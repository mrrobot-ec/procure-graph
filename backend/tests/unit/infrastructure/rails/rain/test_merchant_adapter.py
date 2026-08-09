"""MockMerchantAuthAdapter remains separate from the swappable issuer ports."""

import pytest

from procuregraph.application.ports.card_authorization import CardAuthorizationRequest
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.rails.rain.merchant_adapter import (
    MerchantProfile,
    MockMerchantAuthAdapter,
)


def adapter(issuer) -> MockMerchantAuthAdapter:
    return MockMerchantAuthAdapter(
        issuer,
        {
            "mock-legacybatch": MerchantProfile("LegacyBatch Inc", "5734"),
            "mock-giftcards": MerchantProfile("GiftCardsNow", "5947"),
        },
    )


async def test_port_binding_returns_approved_and_declined_results(issuer, issue_command) -> None:
    card = await issuer.issue_card(issue_command)
    merchant = adapter(issuer)

    decline = await merchant.simulate_authorization(card.id, "mock-giftcards", Money(9_700, "USD"))
    approved = await merchant.simulate_authorization(
        card.id, "mock-legacybatch", Money(1_200, "USD")
    )

    assert decline.approved is False
    assert decline.auth_id is not None
    assert decline.declined_reason == "merchant_not_allowed"
    assert approved.approved is True
    assert approved.auth_id is not None
    assert approved.declined_reason is None

    consumer_result = await merchant.authorize(
        CardAuthorizationRequest(card.id, "mock-giftcards", Money(100, "USD"), "attempt:consumer")
    )
    assert consumer_result.approved is False


async def test_port_binding_rejects_unknown_merchant_and_currency(issuer, issue_command) -> None:
    card = await issuer.issue_card(issue_command)
    merchant = adapter(issuer)

    with pytest.raises(ValueError, match="unknown mock merchant"):
        await merchant.simulate_authorization(card.id, "missing", Money(100, "USD"))
    with pytest.raises(ValueError, match="USD"):
        await merchant.simulate_authorization(card.id, "mock-legacybatch", Money(100, "EUR"))
