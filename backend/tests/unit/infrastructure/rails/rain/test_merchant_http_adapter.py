"""Detailed mock HTTP authorization binding validates all LegacyBatch fields."""

import pytest

from procuregraph.infrastructure.rails.rain.merchant_http_adapter import (
    MockMerchantHttpAdapter,
)
from procuregraph.infrastructure.rails.rain.store import AuthorizationState


def request(card_id: str) -> dict[str, object]:
    return {
        "card_id": card_id,
        "merchant_id": "mock-legacybatch",
        "merchant_name": "LegacyBatch Inc",
        "mcc": "5734",
        "amount_cents": 1_200,
    }


async def test_detailed_binding_returns_rain_transaction_shape(issuer, issue_command) -> None:
    card = await issuer.issue_card(issue_command)
    adapter = MockMerchantHttpAdapter(issuer)

    result = await adapter.simulate_authorization(request(card.id))

    assert result["cardId"] == card.id
    assert result["merchantName"] == "LegacyBatch Inc"
    assert result["merchantCategoryCode"] == "5734"
    assert result["status"] == "completed"
    transactions = await issuer.list_transactions(card.id, AuthorizationState.SETTLED)
    assert [transaction.id for transaction in transactions] == [result["id"]]


async def test_a_decline_remains_terminal_and_is_never_completed(issuer, issue_command) -> None:
    card = await issuer.issue_card(issue_command)
    adapter = MockMerchantHttpAdapter(issuer)
    invalid_merchant = request(card.id)
    invalid_merchant["merchant_id"] = "giftcardhub"

    result = await adapter.simulate_authorization(invalid_merchant)

    assert result["status"] == "declined"
    assert result["declinedReason"] == "merchant_not_allowed"
    assert await issuer.list_transactions(card.id, AuthorizationState.SETTLED) == ()


@pytest.mark.parametrize("field", ["card_id", "merchant_id", "merchant_name", "mcc"])
async def test_detailed_binding_rejects_missing_or_empty_strings(
    issuer, issue_command, field: str
) -> None:
    card = await issuer.issue_card(issue_command)
    adapter = MockMerchantHttpAdapter(issuer)
    invalid = request(card.id)
    invalid[field] = ""

    with pytest.raises(ValueError, match=field):
        await adapter.simulate_authorization(invalid)


@pytest.mark.parametrize("amount", ["1200", True])
async def test_detailed_binding_requires_integer_cents(issuer, issue_command, amount) -> None:
    card = await issuer.issue_card(issue_command)
    adapter = MockMerchantHttpAdapter(issuer)
    invalid = request(card.id)
    invalid["amount_cents"] = amount

    with pytest.raises(ValueError, match="amount_cents"):
        await adapter.simulate_authorization(invalid)
