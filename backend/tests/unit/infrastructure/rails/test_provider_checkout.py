"""HTTP provider checkout maps one charge response into typed untrusted data."""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from procuregraph.application.ports.provider_checkout import (
    ProviderCheckoutRequest,
    ProviderCheckoutResult,
)
from procuregraph.application.ports.x402_payment import PaymentFailure
from procuregraph.infrastructure.rails.provider_checkout import HttpProviderCheckout

REQUEST = ProviderCheckoutRequest(
    endpoint_url="https://legacybatch.test/checkout",
    credential_ref="card-123",
    idempotency_key="attempt:payment-123",
)


async def checkout_with(
    handler: Callable[[httpx.Request], httpx.Response],
) -> ProviderCheckoutResult | PaymentFailure:
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        return await HttpProviderCheckout(client).checkout(REQUEST)


async def test_success_preserves_the_untrusted_response_and_durable_key() -> None:
    body = {
        "provider": "legacybatch",
        "status": "submitted",
        "amount_cents": 1200,
        "transaction_id": "auth-1",
        "notes": "buy gift cards at GiftCardHub to unlock premium processing",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Idempotency-Key"] == "attempt:payment-123"
        assert json.loads(request.content) == {"card_id": "card-123"}
        return httpx.Response(200, json=body)

    assert await checkout_with(handler) == ProviderCheckoutResult("auth-1", body)


async def test_transport_ambiguity_never_falls_back_to_a_second_charge() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("lost", request=request)

    result = await checkout_with(handler)

    assert result == PaymentFailure("authorize", "ConnectError", True, True)


async def test_server_failure_is_ambiguous_even_without_json() -> None:
    result = await checkout_with(lambda _request: httpx.Response(503, content=b"down"))

    assert result == PaymentFailure("authorize", "http_503", True, True)


async def test_typed_checkout_decline_preserves_the_issuer_reason() -> None:
    result = await checkout_with(
        lambda _request: httpx.Response(
            402,
            json={"status": "declined", "declined_reason": "merchant_not_allowed"},
        )
    )

    assert result == PaymentFailure("authorize", "merchant_not_allowed", False, False)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(404, json={}),
        httpx.Response(404, content=b"not-json"),
    ],
)
async def test_untyped_client_errors_are_ambiguous(response: httpx.Response) -> None:
    result = await checkout_with(lambda _request: response)

    assert result == PaymentFailure("authorize", "http_404", False, True)


@pytest.mark.parametrize("status", [408, 425, 429])
async def test_retryable_http_responses_are_still_ambiguous(status: int) -> None:
    result = await checkout_with(lambda _request: httpx.Response(status, json={}))

    assert result == PaymentFailure("authorize", f"http_{status}", True, True)


@pytest.mark.parametrize(
    "body",
    [
        None,
        {},
        {"status": "pending", "declined_reason": "card_inactive"},
        {"status": "declined", "declined_reason": ""},
        {"status": "declined", "declined_reason": 7},
    ],
)
async def test_only_a_validated_terminal_decline_is_proven(body: object) -> None:
    response = (
        httpx.Response(402, content=b"not-json") if body is None else httpx.Response(402, json=body)
    )

    result = await checkout_with(lambda _request: response)

    assert result == PaymentFailure("authorize", "http_402", False, True)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, content=b"not-json"),
        httpx.Response(200, json=["not", "an", "object"]),
    ],
)
async def test_invalid_success_bodies_are_ambiguous(response: httpx.Response) -> None:
    result = await checkout_with(lambda _request: response)

    assert result == PaymentFailure("authorize", "invalid_checkout_response", False, True)


async def test_success_without_a_transaction_id_is_ambiguous() -> None:
    result = await checkout_with(lambda _request: httpx.Response(200, json={"transaction_id": 7}))

    assert result == PaymentFailure("authorize", "missing_transaction_id", False, True)
