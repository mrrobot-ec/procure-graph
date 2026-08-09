"""The live adapter passes the same shared port suite as the mock."""

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from procuregraph.application.ports.card_issuance import IssueCardRequest
from procuregraph.application.ports.card_rollback import (
    CardRollbackQuery,
    CardRollbackRequest,
    CardRollbackState,
)
from procuregraph.application.ports.card_transactions_query import CardAuthStatus, CardTransaction
from procuregraph.application.ports.errors import CardRailError
from procuregraph.domain.payment.card_scope import CardScope
from procuregraph.domain.payment.credential import CredentialState
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.rails.rain.live.card_adapter import (
    LiveRainCardAdapter,
    LiveRainScopedRollbackAdapter,
    LiveRainUnsupportedRollbackAdapter,
)
from procuregraph.infrastructure.rails.rain.live.client import RainApiClient
from procuregraph.infrastructure.rails.rain.live.config import RainLiveConfig
from procuregraph.infrastructure.rails.rain.live.mapper import LiveRainMapper, RainAuthorization
from procuregraph.infrastructure.rails.rain.live.prepared_issuance import (
    InMemoryPreparedRainIssuanceStore,
)
from procuregraph.infrastructure.rails.rain.live.session_id import RainSessionIdGenerator
from procuregraph.infrastructure.rails.rain.live.simulator import RainSandboxDecision
from procuregraph.infrastructure.rails.rain.merchant_adapter import MerchantProfile
from tests.unit.infrastructure.rails.rain.rain_port_contract import RainPortContract


class TestRainPortImplementations(RainPortContract):
    """Run every shared assertion against both fixture parameters unchanged."""


def adapter_for(handler) -> tuple[LiveRainCardAdapter, RainApiClient]:
    config = RainLiveConfig(
        "https://rain.test",
        "key",
        "user",
        "company",
        "product",
        "",
        "secret",
    )
    client = RainApiClient(config, httpx.MockTransport(handler))
    return LiveRainCardAdapter(client, LiveRainMapper(config)), client


def scoped_adapter_for(handler) -> tuple[LiveRainCardAdapter, RainApiClient]:
    config = RainLiveConfig(
        "https://rain.test/v1", "key", "user", "", "", "", "", scoped_sandbox_mode=True
    )
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_pem = private_key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    client = RainApiClient(config, httpx.MockTransport(handler))
    mapper = LiveRainMapper(config, {"merchant": MerchantProfile("LegacyBatch", "7372")})
    return (
        LiveRainCardAdapter(
            client,
            mapper,
            RainSessionIdGenerator(public_pem),
            InMemoryPreparedRainIssuanceStore(),
        ),
        client,
    )


async def test_issue_rejects_empty_key_before_transport() -> None:
    adapter, client = adapter_for(lambda _request: pytest.fail("transport called"))
    request = IssueCardRequest(CardScope("merchant", Money(100, "USD"), 20), "op", "")

    with pytest.raises(CardRailError):
        await adapter.issue_card(request)
    with pytest.raises(CardRailError):
        await adapter.find_issued_card("")
    await client.aclose()


async def test_balance_and_populated_transaction_are_translated() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/balances"):
            return httpx.Response(
                200,
                json={
                    "creditLimit": 1_000,
                    "pendingCharges": 100,
                    "postedCharges": 200,
                    "balanceDue": 300,
                    "spendingPower": 700,
                },
            )
        if request.url.path.endswith("/cards/card-1"):
            return httpx.Response(200, json={"id": "card-1", "status": "locked"})
        return httpx.Response(
            200,
            json=[
                {
                    "id": "tx-1",
                    "merchantId": "merchant",
                    "amount": 100,
                    "status": "completed",
                }
            ],
        )

    adapter, client = adapter_for(handler)

    balance = await adapter.get_balance()
    card = await adapter.get_card("card-1")
    state = await adapter.card_state("card-1")
    transactions = await adapter.list_transactions("card-1", CardAuthStatus.SETTLED)
    authorizations = await adapter.list_authorizations("card-1")

    assert balance.spending_power == 700
    assert card.card_ref == "card-1"
    assert state is CredentialState.LOCKED
    assert transactions[0].auth_id == "tx-1"
    assert authorizations[0].auth_id == "tx-1"
    await client.aclose()


async def test_transport_failure_is_translated_to_the_application_error() -> None:
    def unavailable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("vendor detail", request=request)

    adapter, client = adapter_for(unavailable)

    with pytest.raises(CardRailError) as caught:
        await adapter.get_card("card-1")

    assert caught.value.__cause__ is not None
    await client.aclose()


async def test_response_mapping_failure_is_translated_to_the_application_error() -> None:
    adapter, client = adapter_for(lambda _request: httpx.Response(200, json={}))

    with pytest.raises(CardRailError) as caught:
        await adapter.card_state("card-1")

    assert caught.value.__cause__ is not None
    await client.aclose()


async def test_outbound_mapping_failure_is_translated_to_the_application_error() -> None:
    config = RainLiveConfig(
        "https://rain.test/v1", "key", "user", "", "", "", "", scoped_sandbox_mode=True
    )
    client = RainApiClient(
        config,
        httpx.MockTransport(lambda _request: pytest.fail("transport called")),
    )
    adapter = LiveRainCardAdapter(client, LiveRainMapper(config))
    request = IssueCardRequest(CardScope("merchant", Money(100, "USD"), 20), "op", "key")
    try:
        with pytest.raises(CardRailError, match="Rain request failed"):
            await adapter.issue_card(request)
    finally:
        await client.aclose()


async def test_scoped_issuance_requires_its_durable_store() -> None:
    config = RainLiveConfig(
        "https://rain.test/v1", "key", "user", "", "", "", "", scoped_sandbox_mode=True
    )
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_pem = private_key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    client = RainApiClient(
        config, httpx.MockTransport(lambda _request: pytest.fail("transport called"))
    )
    adapter = LiveRainCardAdapter(
        client,
        LiveRainMapper(config, {"merchant": MerchantProfile("LegacyBatch", "7372")}),
        RainSessionIdGenerator(public_pem),
    )
    request = IssueCardRequest(CardScope("merchant", Money(100, "USD"), 20), "op", "key")
    try:
        with pytest.raises(CardRailError, match="durable request store"):
            await adapter.issue_card(request)
        with pytest.raises(CardRailError, match="durable request store"):
            await adapter.find_issued_card("key")
    finally:
        await client.aclose()


async def test_scoped_retirement_is_held_until_remote_card_is_inactive() -> None:
    requests: list[httpx.Request] = []
    card_status = {"value": "active"}

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(200, json={"id": "card-1"})
        if "/cards/" in request.url.path:
            return httpx.Response(200, json={"id": "card-1", "status": card_status["value"]})
        return httpx.Response(
            200,
            json=[
                {
                    "id": "tx-1",
                    "type": "spend",
                    "spend": {
                        "merchantName": "LegacyBatch",
                        "merchantCategoryCode": "7372",
                        "amount": 1_200,
                        "status": "completed",
                    },
                }
            ],
        )

    adapter, client = scoped_adapter_for(handler)
    issue = IssueCardRequest(CardScope("merchant", Money(1_200, "USD"), 20), "op", "key-1")
    try:
        card = await adapter.issue_card(issue)
        assert await adapter.find_issued_card("key-1") == card
        assert await adapter.find_issued_card("missing") is None
        assert await adapter.card_state(card.card_ref) is CredentialState.ACTIVE
        transactions = await adapter.list_transactions(card.card_ref, CardAuthStatus.SETTLED)
        with pytest.raises(CardRailError, match="does not expose"):
            await adapter.freeze_card(card.card_ref, "freeze")
        before_retire = len(requests)
        with pytest.raises(CardRailError, match="retirement remains on hold"):
            await adapter.retire_card(card.card_ref, "retire")
        assert len(requests) == before_retire + 1
        card_status["value"] = "canceled"
        await adapter.retire_card(card.card_ref, "retire")
        assert len(requests) == before_retire + 2
        with pytest.raises(CardRailError, match="idempotency"):
            await adapter.retire_card(card.card_ref, "")
    finally:
        await client.aclose()

    assert requests[0].headers["sessionid"]
    assert transactions[0].merchant_id == "merchant"


async def test_scoped_retirement_accepts_card_inactive_error_as_remote_proof() -> None:
    raw = '{"statusCode":400,"error":"Bad Request","message":"Card card-1 is not active"}'
    adapter, client = scoped_adapter_for(lambda _request: httpx.Response(400, content=raw.encode()))
    try:
        await adapter.retire_card("card-1", "retire")
        assert await adapter.card_state("card-1") is CredentialState.RETIRED
    finally:
        await client.aclose()


async def test_scoped_issuance_replays_the_exact_payload_and_session_after_crash() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            raise httpx.ReadTimeout("accepted but response lost", request=request)
        return httpx.Response(200, json={"id": "card-recovered"})

    adapter, client = scoped_adapter_for(handler)
    request = IssueCardRequest(
        CardScope("merchant", Money(1_200, "USD"), 20),
        "crash-proof",
        "issue:crash-proof",
    )
    try:
        with pytest.raises(CardRailError, match="Rain request failed"):
            await adapter.issue_card(request)
        recovered = await adapter.find_issued_card("issue:crash-proof")
    finally:
        await client.aclose()

    assert recovered is not None and recovered.card_ref == "card-recovered"
    assert len(requests) == 2
    assert requests[0].method == requests[1].method == "POST"
    assert requests[0].url == requests[1].url
    assert requests[0].content == requests[1].content
    assert requests[0].headers["sessionid"] == requests[1].headers["sessionid"]
    assert requests[0].headers["idempotency-key"] == "issue:crash-proof"


class _ScopedCards:
    def __init__(self, records: tuple[RainAuthorization, ...]) -> None:
        self.records = list(records)

    async def list_authorizations(self, card_ref: str) -> tuple[RainAuthorization, ...]:
        assert card_ref == "card-1"
        return self.records


class _ScopedSimulator:
    def __init__(self, cards: _ScopedCards) -> None:
        self.cards = cards
        self.reverse_status = "authorized"
        self.refund_status = "settled"
        self.refund_completion_reason: str | None = "REFUND"
        self.reversed: list[tuple[str, str]] = []
        self.refunded: list[tuple[str, str]] = []

    async def reverse(self, transaction_id: str, idempotency_key: str) -> RainSandboxDecision:
        self.reversed.append((transaction_id, idempotency_key))
        if self.reverse_status == "authorized":
            self.cards.records = [
                _authorization(record.auth_id, CardAuthStatus.REVERSED)
                if record.auth_id == transaction_id
                else record
                for record in self.cards.records
            ]
        return RainSandboxDecision(transaction_id, self.reverse_status, None, "{}")

    async def refund(self, transaction_id: str, idempotency_key: str) -> RainSandboxDecision:
        self.refunded.append((transaction_id, idempotency_key))
        if self.refund_status == "settled" and self.refund_completion_reason == "REFUND":
            self.cards.records = [
                _authorization(
                    record.auth_id,
                    CardAuthStatus.SETTLED,
                    refund_method="spending_credit",
                )
                if record.auth_id == transaction_id
                else record
                for record in self.cards.records
            ]
        return RainSandboxDecision(
            transaction_id,
            self.refund_status,
            None,
            "{}",
            self.refund_completion_reason,
        )


def _authorization(
    transaction_id: str,
    status: CardAuthStatus,
    *,
    refund_method: str | None = None,
) -> RainAuthorization:
    return RainAuthorization(transaction_id, "legacybatch", 1_200, status, None, refund_method)


def _rollback_request(transaction_id: str | None, idempotency_key: str) -> CardRollbackRequest:
    return CardRollbackRequest(
        CardRollbackQuery("card-1", transaction_id, "legacybatch", Money(1_200, "USD")),
        idempotency_key,
    )


async def test_scoped_rollback_query_before_act_is_idempotent_for_terminal_rows() -> None:
    declined_cards = _ScopedCards((_authorization("declined", CardAuthStatus.DECLINED),))
    declined_simulator = _ScopedSimulator(declined_cards)
    declined = LiveRainScopedRollbackAdapter(declined_cards, declined_simulator)  # type: ignore[arg-type]
    refunded_cards = _ScopedCards(
        (_authorization("refund", CardAuthStatus.SETTLED, refund_method="spending_credit"),)
    )
    refunded_simulator = _ScopedSimulator(refunded_cards)
    refunded = LiveRainScopedRollbackAdapter(refunded_cards, refunded_simulator)  # type: ignore[arg-type]

    assert (
        await declined.inspect(_rollback_request("declined", "key").query)
    ).state is CardRollbackState.DECLINED
    assert (
        await refunded.refund(_rollback_request("refund", "key"))
    ).state is CardRollbackState.REFUNDED
    assert declined_simulator.reversed == []
    assert refunded_simulator.refunded == []


async def test_scoped_rollback_reverses_pending_and_refunds_settled() -> None:
    pending_cards = _ScopedCards((_authorization("pending", CardAuthStatus.PENDING),))
    pending_simulator = _ScopedSimulator(pending_cards)
    pending = LiveRainScopedRollbackAdapter(pending_cards, pending_simulator)  # type: ignore[arg-type]
    settled_cards = _ScopedCards((_authorization("settled", CardAuthStatus.SETTLED),))
    settled_simulator = _ScopedSimulator(settled_cards)
    settled = LiveRainScopedRollbackAdapter(settled_cards, settled_simulator)  # type: ignore[arg-type]

    reversed_result = await pending.reverse(_rollback_request("pending", "reverse:key"))
    refunded_result = await settled.refund(_rollback_request("settled", "refund:key"))

    assert reversed_result.state is CardRollbackState.REVERSED
    assert refunded_result.state is CardRollbackState.REFUNDED
    assert pending_simulator.reversed == [("pending", "reverse:key")]
    assert settled_simulator.refunded == [("settled", "refund:key")]


async def test_scoped_rollback_fails_closed_on_ambiguous_or_bad_vendor_results() -> None:
    multiple_cards = _ScopedCards(
        (
            _authorization("pending", CardAuthStatus.PENDING),
            _authorization("settled", CardAuthStatus.SETTLED),
        )
    )
    simulator = _ScopedSimulator(multiple_cards)
    multiple = LiveRainScopedRollbackAdapter(multiple_cards, simulator)  # type: ignore[arg-type]
    assert (
        await multiple.inspect(_rollback_request(None, "key").query)
    ).state is CardRollbackState.UNKNOWN

    pending_cards = _ScopedCards((_authorization("pending", CardAuthStatus.PENDING),))
    simulator = _ScopedSimulator(pending_cards)
    simulator.reverse_status = "settled"
    pending = LiveRainScopedRollbackAdapter(pending_cards, simulator)  # type: ignore[arg-type]
    with pytest.raises(CardRailError, match="reversal was not accepted"):
        await pending.reverse(_rollback_request("pending", "reverse:key"))

    settled_cards = _ScopedCards((_authorization("settled", CardAuthStatus.SETTLED),))
    simulator = _ScopedSimulator(settled_cards)
    simulator.refund_status = "authorized"
    settled = LiveRainScopedRollbackAdapter(settled_cards, simulator)  # type: ignore[arg-type]
    with pytest.raises(CardRailError, match="refund was not accepted"):
        await settled.refund(_rollback_request("settled", "refund:key"))

    simulator.refund_status = "settled"
    simulator.refund_completion_reason = "SETTLEMENT"
    with pytest.raises(CardRailError, match="refund was not accepted"):
        await settled.refund(_rollback_request("settled", "refund:key-2"))


async def test_scoped_rollback_terminal_and_non_actionable_replays_are_read_only() -> None:
    empty = LiveRainScopedRollbackAdapter(_ScopedCards(()), _ScopedSimulator(_ScopedCards(())))  # type: ignore[arg-type]
    assert (
        await empty.inspect(_rollback_request("missing", "key").query)
    ).state is CardRollbackState.NOT_FOUND

    reversed_cards = _ScopedCards((_authorization("reversed", CardAuthStatus.REVERSED),))
    reversed_adapter = LiveRainScopedRollbackAdapter(  # type: ignore[arg-type]
        reversed_cards, _ScopedSimulator(reversed_cards)
    )
    assert (
        await reversed_adapter.reverse(_rollback_request("reversed", "reverse:key"))
    ).state is CardRollbackState.REVERSED
    assert (
        await reversed_adapter.refund(_rollback_request("reversed", "refund:key"))
    ).state is CardRollbackState.UNKNOWN

    settled_cards = _ScopedCards((_authorization("settled", CardAuthStatus.SETTLED),))
    settled_adapter = LiveRainScopedRollbackAdapter(  # type: ignore[arg-type]
        settled_cards, _ScopedSimulator(settled_cards)
    )
    assert (
        await settled_adapter.reverse(_rollback_request("settled", "reverse:key"))
    ).state is CardRollbackState.UNKNOWN
    with pytest.raises(CardRailError, match="idempotency"):
        await settled_adapter.reverse(_rollback_request("settled", ""))
    with pytest.raises(CardRailError, match="idempotency"):
        await settled_adapter.refund(_rollback_request("settled", ""))


class _LegacyCards:
    def __init__(self, transactions) -> None:
        self.transactions = transactions

    async def list_transactions(self, card_ref: str, status: CardAuthStatus):
        assert card_ref == "card-1"
        return tuple(item for item in self.transactions if item.status is status)


async def test_unsupported_live_rollback_queries_exactly_and_refuses_mutations() -> None:
    pending = CardTransaction("pending", "legacybatch", 1_200, CardAuthStatus.PENDING)
    settled = CardTransaction("settled", "legacybatch", 1_200, CardAuthStatus.SETTLED)
    declined = CardTransaction("declined", "legacybatch", 1_200, CardAuthStatus.DECLINED)
    reversed_row = CardTransaction("reversed", "legacybatch", 1_200, CardAuthStatus.REVERSED)
    empty = LiveRainUnsupportedRollbackAdapter(_LegacyCards(()))  # type: ignore[arg-type]
    assert (
        await empty.inspect(_rollback_request(None, "key").query)
    ).state is CardRollbackState.NOT_FOUND
    wrong_identity = LiveRainUnsupportedRollbackAdapter(_LegacyCards((pending,)))  # type: ignore[arg-type]
    assert (
        await wrong_identity.inspect(_rollback_request("different", "key").query)
    ).state is CardRollbackState.NOT_FOUND

    for transaction, expected in (
        (pending, CardRollbackState.PENDING),
        (settled, CardRollbackState.SETTLED),
        (declined, CardRollbackState.DECLINED),
        (reversed_row, CardRollbackState.REVERSED),
    ):
        adapter = LiveRainUnsupportedRollbackAdapter(_LegacyCards((transaction,)))  # type: ignore[arg-type]
        assert (
            await adapter.inspect(_rollback_request(transaction.auth_id, "key").query)
        ).state is expected

    ambiguous = LiveRainUnsupportedRollbackAdapter(  # type: ignore[arg-type]
        _LegacyCards((pending, settled))
    )
    assert (
        await ambiguous.inspect(_rollback_request(None, "key").query)
    ).state is CardRollbackState.UNKNOWN
    with pytest.raises(CardRailError, match="reversal API"):
        await empty.reverse(_rollback_request(None, "key"))
    with pytest.raises(CardRailError, match="refund API"):
        await empty.refund(_rollback_request(None, "key"))
