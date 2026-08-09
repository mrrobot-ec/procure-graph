"""MerchantAuthSimulatorClient: mapping the mock-Rain vendor transaction shape
(research/01 §5) into the vendor-neutral AuthorizationOutcome."""

import json

import httpx
import pytest
import respx

from providers_mock.merchant_auth import MerchantAuthSimulatorClient, MerchantIdentity

AUTHORIZE_URL = "http://backend.test/mock-rain/authorize"
MERCHANT = MerchantIdentity(merchant_id="legacybatch", merchant_name="LegacyBatch Inc", mcc="5734")


def approved_transaction() -> dict:
    return {
        "id": "7b0c-tx",
        "type": "spend",
        "cardId": "c-123",
        "amount": 1200,
        "currency": "USD",
        "merchantId": "legacybatch",
        "status": "pending",
        "declinedReason": None,
    }


async def test_approved_authorization_maps_to_outcome(respx_mock: respx.MockRouter):
    route = respx_mock.post(AUTHORIZE_URL).respond(200, json=approved_transaction())
    async with httpx.AsyncClient() as http:
        outcome = await MerchantAuthSimulatorClient(AUTHORIZE_URL, http).authorize(
            "c-123", MERCHANT, 1200
        )
    assert outcome.approved is True
    assert outcome.status == "pending"
    assert outcome.declined_reason is None
    assert outcome.transaction_id == "7b0c-tx"
    sent = route.calls.last.request
    assert sent.headers["content-type"] == "application/json"
    body = json.loads(sent.content)
    assert body == {
        "card_id": "c-123",
        "merchant_id": "legacybatch",
        "merchant_name": "LegacyBatch Inc",
        "mcc": "5734",
        "amount_cents": 1200,
    }


async def test_declined_authorization_maps_reason(respx_mock: respx.MockRouter):
    declined = approved_transaction() | {
        "status": "declined",
        "declinedReason": "merchant_not_allowed",
        "merchantId": "mock-giftcards",
    }
    respx_mock.post(AUTHORIZE_URL).respond(200, json=declined)
    async with httpx.AsyncClient() as http:
        outcome = await MerchantAuthSimulatorClient(AUTHORIZE_URL, http).authorize(
            "c-123", MERCHANT, 9700
        )
    assert outcome.approved is False
    assert outcome.status == "declined"
    assert outcome.declined_reason == "merchant_not_allowed"


async def test_missing_transaction_id_maps_to_none(respx_mock: respx.MockRouter):
    body = approved_transaction()
    del body["id"]
    respx_mock.post(AUTHORIZE_URL).respond(200, json=body)
    async with httpx.AsyncClient() as http:
        outcome = await MerchantAuthSimulatorClient(AUTHORIZE_URL, http).authorize(
            "c-123", MERCHANT, 1200
        )
    assert outcome.transaction_id is None


async def test_http_error_raises(respx_mock: respx.MockRouter):
    respx_mock.post(AUTHORIZE_URL).respond(500, json={"error": "boom"})
    async with httpx.AsyncClient() as http:
        with pytest.raises(httpx.HTTPStatusError):
            await MerchantAuthSimulatorClient(AUTHORIZE_URL, http).authorize(
                "c-123", MERCHANT, 1200
            )
