"""All community-corroborated Rain vocabulary stays inside one mapper."""

import json
from datetime import UTC, datetime

import pytest

from procuregraph.application.ports.card_issuance import IssueCardRequest
from procuregraph.application.ports.card_transactions_query import CardAuthStatus
from procuregraph.domain.payment.card_scope import CardScope
from procuregraph.domain.payment.credential import CredentialState
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.rails.rain.live.config import RainLiveConfig
from procuregraph.infrastructure.rails.rain.live.errors import RainProtocolError
from procuregraph.infrastructure.rails.rain.live.mapper import LiveRainMapper
from procuregraph.infrastructure.rails.rain.merchant_adapter import MerchantProfile

NOW = datetime(2026, 8, 8, 12, 0, tzinfo=UTC)


def mapper(*, product_id: str = "product-1", product_ref: str = "ref-1") -> LiveRainMapper:
    return LiveRainMapper(
        RainLiveConfig(
            api_base_url="https://rain.test",
            api_key="key",
            user_id="user/1",
            company_id="company/1",
            product_id=product_id,
            product_ref=product_ref,
            webhook_secret="secret",  # noqa: S106  # test-only HMAC input
        )
    )


def request(currency: str = "USD") -> IssueCardRequest:
    return IssueCardRequest(
        CardScope("merchant-1", Money(1_200, currency), 20),
        "operation-1",
        "issue-1",
    )


def scoped_mapper(
    merchants: dict[str, MerchantProfile] | None = None,
    *,
    now=NOW,
) -> LiveRainMapper:
    config = RainLiveConfig(
        api_base_url="https://rain.test/v1",
        api_key="key",
        user_id="user/1",
        company_id="",
        product_id="",
        product_ref="",
        webhook_secret="",
        scoped_sandbox_mode=True,
    )
    return LiveRainMapper(
        config,
        merchants or {"merchant-1": MerchantProfile("LegacyBatch", "7372")},
        lambda: now,
    )


def test_issue_request_contains_every_scoping_control_and_marker() -> None:
    mapped = mapper().issue(request())

    assert mapped.method == "POST"
    assert mapped.path == "/users/user%2F1/cards"
    assert mapped.headers == {"Idempotency-Key": "issue-1"}
    assert mapped.payload is not None
    assert mapped.payload["limit"] == {"amount": 1_200, "frequency": "perAuthorization"}
    assert mapped.payload["spendingControls"] == {
        "merchantIds": ["merchant-1"],
        "singleUse": True,
        "expiresAfterMinutes": 20,
        "recurringAllowed": False,
    }
    configuration = mapped.payload["configuration"]
    assert isinstance(configuration, dict)
    assert configuration["productId"] == "product-1"
    assert configuration["productRef"] == "ref-1"
    assert "[procuregraph:issue-1]" in str(configuration["displayName"])


def test_scoped_issue_maps_amount_mcc_expiry_session_and_root_endpoint() -> None:
    mapped = scoped_mapper().issue(request(), "encrypted-session")

    assert mapped.path == "/issuing/users/user%2F1/cards/scoped"
    assert mapped.headers == {
        "Idempotency-Key": "issue-1",
        "sessionid": "encrypted-session",
    }
    assert mapped.payload == {
        "amountInUSDCents": 1_200,
        "allowedMccs": ["7372"],
        "expiresAt": "2026-08-08T12:20:00Z",
    }
    assert scoped_mapper().card("card/1").path == "/issuing/cards/card%2F1"


def test_scoped_issue_rejects_bad_inputs() -> None:
    with pytest.raises(ValueError, match="USD"):
        scoped_mapper().issue(request("EUR"), "session")
    with pytest.raises(RainProtocolError, match="sessionid"):
        scoped_mapper().issue(request(), None)
    with pytest.raises(RainProtocolError, match="profile"):
        scoped_mapper({"other": MerchantProfile("Other", "7372")}).issue(request(), "session")
    with pytest.raises(RainProtocolError, match="four digits"):
        scoped_mapper({"merchant-1": MerchantProfile("LegacyBatch", "bad")}).issue(
            request(), "session"
        )
    with pytest.raises(RainProtocolError, match="timezone-aware"):
        scoped_mapper(now=NOW.replace(tzinfo=None)).issue(request(), "session")


def test_optional_product_selectors_and_non_usd_rejection() -> None:
    configuration = mapper(product_id="", product_ref="").issue(request()).payload
    assert isinstance(configuration, dict)
    assert configuration["configuration"] == {"displayName": "operation-1 [procuregraph:issue-1]"}

    with pytest.raises(ValueError, match="USD"):
        mapper().issue(request("EUR"))


def test_find_issue_accepts_supported_collection_envelopes_and_skips_near_misses() -> None:
    rain_mapper = mapper()
    lookup = rain_mapper.find_issue()
    assert lookup.query == {"userId": "user/1", "limit": 100}
    expected = {
        "id": "card-1",
        "configuration": {"displayName": "operation [procuregraph:issue-1]"},
    }
    near_misses = [
        {"id": "card-bad-1", "configuration": None},
        {"id": "card-bad-2", "configuration": {"displayName": 42}},
    ]

    for response in (
        [*near_misses, expected],
        {"cards": [*near_misses, expected]},
        {"data": [expected]},
        {"results": [expected]},
    ):
        assert rain_mapper.find_issued_card(response, "issue-1").card_ref == "card-1"  # type: ignore[union-attr]  # fixture guarantees a found card
    assert rain_mapper.find_issued_card(near_misses, "missing") is None


def test_card_and_lifecycle_mapping() -> None:
    rain_mapper = mapper()

    assert rain_mapper.issued_card({"id": "card-1"}).card_ref == "card-1"
    assert rain_mapper.card("card/1").path == "/cards/card%2F1"
    assert rain_mapper.freeze("card/1", "freeze").path == "/cards/card%2F1"
    assert rain_mapper.freeze("card-1", "freeze").payload == {"status": "locked"}
    assert rain_mapper.retire("card-1", "retire").payload == {"status": "canceled"}
    assert rain_mapper.card_state({"status": "active"}) is CredentialState.ACTIVE
    assert rain_mapper.card_state({"status": "notActivated"}) is CredentialState.LOCKED
    assert rain_mapper.card_state({"status": "locked"}) is CredentialState.LOCKED
    assert rain_mapper.card_state({"status": "canceled"}) is CredentialState.RETIRED

    with pytest.raises(RainProtocolError, match="missing id"):
        rain_mapper.issued_card({})
    with pytest.raises(RainProtocolError, match="unknown Rain card status"):
        rain_mapper.card_state({"status": "mystery"})


def test_every_transaction_status_maps_both_directions() -> None:
    rain_mapper = mapper()
    wire = {
        CardAuthStatus.PENDING: "pending",
        CardAuthStatus.SETTLED: "completed",
        CardAuthStatus.DECLINED: "declined",
        CardAuthStatus.REVERSED: "reversed",
    }
    response = [
        {
            "id": f"tx-{index}",
            "merchantId": None if index == 0 else "merchant-1",
            "amount": 100 + index,
            "status": status,
        }
        for index, status in enumerate(wire.values())
    ]

    for expected, rain_status in wire.items():
        query = rain_mapper.transactions("card-1", expected)
        assert query.query is not None
        assert query.query["status"] == rain_status
        mapped = rain_mapper.card_transactions({"transactions": response}, expected)
        assert len(mapped) == 1
        assert mapped[0].status is expected
    assert (
        rain_mapper.card_transactions({"data": response}, CardAuthStatus.PENDING)[0].merchant_id
        == ""
    )


def test_authorization_query_retains_actual_decline_reason() -> None:
    rain_mapper = mapper()

    query = rain_mapper.authorizations("card-1")
    records = rain_mapper.authorization_records(
        [
            {
                "id": "tx-1",
                "merchantId": "merchant-1",
                "amount": 100,
                "status": "declined",
                "declinedReason": "merchant_not_allowed",
            }
        ]
    )

    assert query.query == {"cardId": "card-1", "type": "spend", "limit": 100}
    assert records[0].declined_reason == "merchant_not_allowed"


def test_scoped_transactions_map_nested_spends_and_ignore_other_types() -> None:
    rain_mapper = scoped_mapper()
    response = [
        {"id": "collateral", "type": "collateral", "collateral": {}},
        {
            "id": "tx-1",
            "type": "spend",
            "spend": {
                "merchantName": "LegacyBatch",
                "merchantCategoryCode": "7372",
                "merchantId": "rain-merchant",
                "amount": 1_200,
                "status": "completed",
                "declinedReason": None,
            },
        },
    ]

    query = rain_mapper.transactions("card-1", CardAuthStatus.SETTLED)
    records = rain_mapper.card_transactions(response, CardAuthStatus.SETTLED)

    assert query.path == "/issuing/transactions"
    assert query.query == {"cardId": "card-1", "limit": 20}
    assert rain_mapper.authorizations("card-1").query == {"cardId": "card-1", "limit": 20}
    assert records[0].merchant_id == "merchant-1"
    assert rain_mapper.authorization_records(response)[0].auth_id == "tx-1"


def test_scoped_transaction_falls_back_to_rain_merchant_and_validates_spend() -> None:
    unknown = [
        {
            "id": "tx-1",
            "type": "spend",
            "spend": {
                "merchantName": "Unknown",
                "merchantCategoryCode": "5947",
                "merchantId": "rain-merchant",
                "amount": 1,
                "status": "pending",
            },
        }
    ]
    assert (
        scoped_mapper().card_transactions(unknown, CardAuthStatus.PENDING)[0].merchant_id
        == "rain-merchant"
    )
    padded = [
        {
            "id": "tx-padded",
            "type": "spend",
            "spend": {
                "merchantName": "LegacyBatch              ",
                "merchantCategoryCode": "7372 ",
                "amount": 1,
                "status": "completed",
            },
        }
    ]
    assert (
        scoped_mapper().card_transactions(padded, CardAuthStatus.SETTLED)[0].merchant_id
        == "merchant-1"
    )
    with pytest.raises(RainProtocolError, match="spend object"):
        scoped_mapper().card_transactions(
            [{"id": "tx", "type": "spend", "spend": None}], CardAuthStatus.PENDING
        )


def test_sandbox_simulation_request_and_response_mapping() -> None:
    rain_mapper = scoped_mapper()
    merchant = MerchantProfile("GiftCardHub", "5947")
    funding = rain_mapper.fund_collateral("contract-1", 1_200)
    authorization = rain_mapper.simulate_authorization("card-1", merchant, 1, "authorize:test")
    settlement = rain_mapper.settle("tx/1", 1_000, "settle:test")
    reversal = rain_mapper.reverse("tx/1", "reverse:test")
    refund = rain_mapper.refund("tx/1", "refund:test")
    decision = rain_mapper.simulation_result(
        {
            "transactionId": "tx-1",
            "status": "declined",
            "declinedReason": "blocked_mcc",
            "completionReason": "REFUND",
        }
    )
    live_wordings = tuple(
        rain_mapper.simulation_result(
            {
                "transactionId": f"tx-{index}",
                "status": "declined",
                "declinedReason": wording,
            }
        )
        for index, wording in enumerate(
            ("scoped card mcc not allowed", "scoped_card_mcc_not_allowed")
        )
    )

    assert funding.payload == {"contractId": "contract-1", "currency": "rusd", "amount": 1_200}
    assert rain_mapper.funded_transaction_id({"transactionId": "fund-1"}) == "fund-1"
    assert rain_mapper.funded_transaction_id({"id": "fund-2"}) == "fund-2"
    assert rain_mapper.funded_transaction_id({}) == ""
    assert authorization.payload == {
        "cardId": "card-1",
        "amount": 1,
        "currency": "USD",
        "merchantName": "GiftCardHub [procuregraph:authorize:test]",
        "merchantCategoryCode": "5947",
    }
    assert authorization.payload is not None and "declineReason" not in authorization.payload
    assert settlement.path == "/simulate/transactions/tx%2F1/settle"
    assert settlement.payload == {"amount": 1_000}
    assert reversal.path == "/simulate/transactions/tx%2F1/reverse"
    assert reversal.payload == {}
    assert refund.path == "/simulate/transactions/tx%2F1/refund"
    assert refund.payload == {}
    assert decision.declined_reason == "blocked_mcc"
    assert decision.completion_reason == "REFUND"
    assert all(result.declined_reason == "blocked_mcc" for result in live_wordings)


@pytest.mark.parametrize(
    ("operation", "message"),
    [
        ("contract", "contract id"),
        ("funds", "must not be negative"),
        ("amount", "must be positive"),
        ("mcc", "four digits"),
        ("settlement", "must not be negative"),
        ("status", "unknown Rain simulation status"),
    ],
)
def test_sandbox_simulation_invalid_inputs_fail_closed(operation: str, message: str) -> None:
    rain_mapper = scoped_mapper()
    with pytest.raises(RainProtocolError, match=message):
        if operation == "contract":
            rain_mapper.fund_collateral("", 1)
        elif operation == "funds":
            rain_mapper.fund_collateral("contract", -1)
        elif operation == "amount":
            rain_mapper.simulate_authorization("card", MerchantProfile("Name", "7372"), 0, "test")
        elif operation == "mcc":
            rain_mapper.simulate_authorization("card", MerchantProfile("Name", "bad"), 1, "test")
        elif operation == "settlement":
            rain_mapper.settle("tx", -1, "test")
        else:
            rain_mapper.simulation_result({"transactionId": "tx", "status": "mystery"})


def test_authorization_decline_reason_must_be_a_string_or_null() -> None:
    with pytest.raises(RainProtocolError, match="declinedReason"):
        mapper().authorization_records(
            [
                {
                    "id": "tx-1",
                    "merchantId": "merchant-1",
                    "amount": 100,
                    "status": "declined",
                    "declinedReason": 42,
                }
            ]
        )


def test_optional_sandbox_strings_must_be_non_empty_strings_or_null() -> None:
    with pytest.raises(RainProtocolError, match="refundMethod"):
        scoped_mapper().authorization_records(
            [
                {
                    "id": "tx-1",
                    "type": "spend",
                    "spend": {
                        "merchantName": "LegacyBatch",
                        "merchantCategoryCode": "7372",
                        "amount": 100,
                        "status": "completed",
                        "refundMethod": 42,
                    },
                }
            ]
        )
    with pytest.raises(RainProtocolError, match="completionReason"):
        scoped_mapper().simulation_result(
            {"transactionId": "tx-1", "status": "settled", "completionReason": ""}
        )


def test_balance_mapping_uses_company_scope() -> None:
    rain_mapper = mapper()
    assert rain_mapper.balance().path == "/companies/company%2F1/balances"

    balance = rain_mapper.balance_snapshot(
        {
            "creditLimit": 1_000,
            "pendingCharges": 100,
            "postedCharges": 200,
            "balanceDue": 300,
            "spendingPower": 700,
        }
    )
    assert balance.spending_power == 700


def test_webhook_mapping_distinguishes_card_and_transaction_events() -> None:
    rain_mapper = mapper()
    card_body = json.dumps(
        {
            "id": "wh-card",
            "resourceType": "card",
            "resourceAction": "updated",
            "resource": {"id": "card-1"},
        }
    ).encode()
    card_event = rain_mapper.webhook_event(card_body, "hash-card")
    assert card_event.attempt_transition is None
    transaction_body = json.dumps(
        {
            "id": "wh-tx",
            "resourceType": "transaction",
            "resourceAction": "updated",
            "resource": {"id": "tx-1", "cardId": "card-1", "status": "completed"},
        }
    ).encode()
    transaction = rain_mapper.webhook_event(transaction_body, "hash-tx")
    assert transaction.attempt_transition is not None
    assert transaction.attempt_transition.status is CardAuthStatus.SETTLED


@pytest.mark.parametrize(
    ("operation", "value", "message"),
    [
        ("issued", [], "must be an object"),
        ("items", {}, "must be a list"),
        ("items", ["bad"], "entries must be objects"),
        ("transaction_status", [{"status": "unknown"}], "unknown"),
        (
            "transaction",
            [{"id": "", "merchantId": "m", "amount": 1, "status": "pending"}],
            "non-empty string",
        ),
        (
            "transaction",
            [{"id": "tx", "merchantId": 2, "amount": 1, "status": "pending"}],
            "string or null",
        ),
        (
            "transaction",
            [{"id": "tx", "merchantId": "m", "amount": True, "status": "pending"}],
            "integer",
        ),
    ],
)
def test_invalid_success_shapes_fail_closed(operation: str, value: object, message: str) -> None:
    rain_mapper = mapper()

    with pytest.raises(RainProtocolError, match=message):
        if operation == "issued":
            rain_mapper.issued_card(value)
        elif operation == "items":
            rain_mapper.card_transactions(value, CardAuthStatus.PENDING)
        else:
            rain_mapper.card_transactions(value, CardAuthStatus.PENDING)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (b"not-json", "valid JSON"),
        (b"[]", "must be an object"),
        (b'{"id":"wh","resourceType":"card","resourceAction":"created"}', "resource"),
        (
            b'{"id":"","resourceType":"card","resourceAction":"created","resource":{}}',
            "non-empty string",
        ),
    ],
)
def test_invalid_webhook_shapes_fail_closed(body: bytes, message: str) -> None:
    with pytest.raises(RainProtocolError, match=message):
        mapper().webhook_event(body, "hash")
