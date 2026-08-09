"""The live simulator calls Rain directly and never forces a decline reason."""

import json

import httpx
import pytest

from procuregraph.application.ports.card_authorization import CardAuthorizationRequest
from procuregraph.application.ports.errors import CardRailError
from procuregraph.application.ports.merchant_auth_simulator import AuthorizationResult
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.rails.rain.live.client import RainApiClient
from procuregraph.infrastructure.rails.rain.live.config import RainLiveConfig
from procuregraph.infrastructure.rails.rain.live.errors import RainApiError
from procuregraph.infrastructure.rails.rain.live.mapper import LiveRainMapper
from procuregraph.infrastructure.rails.rain.live.simulator import (
    LiveRainSandboxAuthorizationStrategy,
    LiveRainSandboxProbeAuthorizationStrategy,
    LiveRainSandboxSimulator,
    _inactive_card_decline,
)
from procuregraph.infrastructure.rails.rain.merchant_adapter import MerchantProfile


def config() -> RainLiveConfig:
    return RainLiveConfig(
        api_base_url="https://rain.test/v1",
        api_key="key",
        user_id="user",
        company_id="",
        product_id="",
        product_ref="",
        webhook_secret="",
        scoped_sandbox_mode=True,
    )


def authorization_request(
    merchant_id: str, amount: Money | None = None
) -> CardAuthorizationRequest:
    return CardAuthorizationRequest(
        "card-1", merchant_id, amount or Money(1_200, "USD"), f"test:{merchant_id}"
    )


async def test_simulator_funds_authorizes_and_settles_with_raw_evidence() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/collateral/fund"):
            return httpx.Response(200, content=b'{"transactionId":"fund-1"}')
        if request.url.path.endswith("/authorize"):
            return httpx.Response(200, content=b'{"transactionId":"tx-1","status":"authorized"}')
        if request.url.path.endswith("/reverse"):
            return httpx.Response(200, content=b'{"transactionId":"tx-1","status":"authorized"}')
        if request.url.path.endswith("/refund"):
            return httpx.Response(
                200,
                content=b'{"transactionId":"tx-1","status":"settled","completionReason":"REFUND"}',
            )
        return httpx.Response(200, content=b'{"transactionId":"tx-1","status":"settled"}')

    rain_config = config()
    client = RainApiClient(rain_config, httpx.MockTransport(handler))
    simulator = LiveRainSandboxSimulator(client, LiveRainMapper(rain_config))
    try:
        assert await simulator.fund_collateral("contract", 1_200) == "fund-1"
        approved = await simulator.authorize(
            "card-1", MerchantProfile("LegacyBatch", "7372"), 1_200, "authorize:test"
        )
        settled = await simulator.settle(approved.transaction_id, 1_200, "settle:test")
        reversed_decision = await simulator.reverse(approved.transaction_id, "reverse:test")
        refunded = await simulator.refund(approved.transaction_id, "refund:test")
    finally:
        await client.aclose()

    authorize_body = json.loads(requests[1].content)
    assert "declineReason" not in authorize_body
    assert approved.raw_json == '{"transactionId":"tx-1","status":"authorized"}'
    assert settled.status == "settled"
    assert reversed_decision.status == "authorized"
    assert refunded.status == "settled"


async def test_demo_strategy_returns_real_decline_and_settles_approval() -> None:
    statuses = iter(
        (
            {"transactionId": "tx-declined", "status": "declined", "declinedReason": "blocked_mcc"},
            {"transactionId": "tx-approved", "status": "authorized"},
            {"transactionId": "tx-approved", "status": "settled"},
        )
    )

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=next(statuses))

    merchants = {
        "legacybatch": MerchantProfile("LegacyBatch", "7372"),
        "giftcardhub": MerchantProfile("GiftCardHub", "5947"),
    }
    rain_config = config()
    client = RainApiClient(rain_config, httpx.MockTransport(handler))
    strategy = LiveRainSandboxAuthorizationStrategy(
        LiveRainSandboxSimulator(client, LiveRainMapper(rain_config)), merchants
    )
    try:
        declined = await strategy.authorize(authorization_request("giftcardhub", Money(1, "USD")))
        approved = await strategy.authorize(authorization_request("legacybatch"))
    finally:
        await client.aclose()

    assert declined.approved is False
    assert declined.declined_reason == "blocked_mcc"
    assert declined.raw_authorization is not None
    assert declined.raw_settlement is None
    assert approved.approved is True
    assert approved.raw_authorization is not None
    assert approved.raw_settlement is not None


async def test_probe_strategy_never_settles_an_unexpected_approval() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"transactionId": "tx-probe", "status": "authorized"})

    rain_config = config()
    client = RainApiClient(rain_config, httpx.MockTransport(handler))
    strategy = LiveRainSandboxProbeAuthorizationStrategy(
        LiveRainSandboxSimulator(client, LiveRainMapper(rain_config)),
        {"giftcardhub": MerchantProfile("GiftCardHub", "5947")},
    )
    try:
        result = await strategy.authorize(authorization_request("giftcardhub"))
    finally:
        await client.aclose()

    assert result.approved is True
    assert result.raw_authorization is not None
    assert result.raw_settlement is None
    assert [request.url.path for request in requests] == ["/v1/simulate/transactions/authorize"]


async def test_demo_strategy_maps_the_sandbox_post_use_inactive_response() -> None:
    raw = '{"statusCode":400,"error":"Bad Request","message":"Card card-1 is not active"}'
    rain_config = config()
    client = RainApiClient(
        rain_config,
        httpx.MockTransport(lambda _request: httpx.Response(400, content=raw.encode())),
    )
    strategy = LiveRainSandboxAuthorizationStrategy(
        LiveRainSandboxSimulator(client, LiveRainMapper(rain_config)),
        {"legacybatch": MerchantProfile("LegacyBatch", "7372")},
    )
    try:
        declined = await strategy.authorize(authorization_request("legacybatch"))
    finally:
        await client.aclose()

    assert declined == AuthorizationResult(
        False,
        None,
        "card_inactive",
        raw_authorization=raw,
    )


def test_inactive_mapping_rejects_unrelated_failures() -> None:
    assert _inactive_card_decline(CardRailError("ambiguous")) is None
    try:
        raise CardRailError("wrapped") from RainApiError(
            400,
            "Bad Request",
            "Card scope is malformed",
        )
    except CardRailError as error:
        assert _inactive_card_decline(error) is None


async def test_strategy_and_transport_fail_closed() -> None:
    rain_config = config()
    client = RainApiClient(
        rain_config,
        httpx.MockTransport(lambda _request: httpx.Response(503, json={"error": "down"})),
    )
    simulator = LiveRainSandboxSimulator(client, LiveRainMapper(rain_config))
    strategy = LiveRainSandboxAuthorizationStrategy(
        simulator, {"legacybatch": MerchantProfile("LegacyBatch", "7372")}
    )
    try:
        with pytest.raises(ValueError, match="USD"):
            await strategy.authorize(
                CardAuthorizationRequest("card", "legacybatch", Money(1, "EUR"), "test")
            )
        with pytest.raises(CardRailError, match="profile"):
            await strategy.authorize(
                CardAuthorizationRequest("card", "missing", Money(1, "USD"), "test")
            )
        with pytest.raises(CardRailError, match="simulation failed"):
            await strategy.authorize(
                CardAuthorizationRequest("card", "legacybatch", Money(1, "USD"), "test")
            )
        with pytest.raises(CardRailError, match="simulation failed"):
            await simulator.authorize("card", MerchantProfile("LegacyBatch", "7372"), 1, "test")
    finally:
        await client.aclose()


async def test_strategy_rejects_non_settled_capture() -> None:
    statuses = iter(
        (
            {"transactionId": "tx", "status": "authorized"},
            {"transactionId": "tx", "status": "authorized"},
        )
    )
    rain_config = config()
    client = RainApiClient(
        rain_config,
        httpx.MockTransport(lambda _request: httpx.Response(200, json=next(statuses))),
    )
    strategy = LiveRainSandboxAuthorizationStrategy(
        LiveRainSandboxSimulator(client, LiveRainMapper(rain_config)),
        {"legacybatch": MerchantProfile("LegacyBatch", "7372")},
    )
    try:
        with pytest.raises(CardRailError, match="did not settle"):
            await strategy.authorize(
                CardAuthorizationRequest("card", "legacybatch", Money(1, "USD"), "test")
            )
    finally:
        await client.aclose()


async def test_simulator_translates_outbound_and_response_mapping_errors() -> None:
    rain_config = config()
    client = RainApiClient(
        rain_config,
        httpx.MockTransport(lambda _request: httpx.Response(200, json={})),
    )
    simulator = LiveRainSandboxSimulator(client, LiveRainMapper(rain_config))
    try:
        with pytest.raises(CardRailError, match="simulation failed"):
            await simulator.authorize("card", MerchantProfile("Bad MCC", "bad"), 1, "test")
        with pytest.raises(CardRailError, match="simulation failed"):
            await simulator.authorize("card", MerchantProfile("LegacyBatch", "7372"), 1, "test")
    finally:
        await client.aclose()
