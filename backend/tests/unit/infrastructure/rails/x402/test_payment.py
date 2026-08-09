from __future__ import annotations

import httpx
import pytest
from conftest import (
    TX_HASH,
    MemoryStore,
    RecordingSigner,
    StubIdGenerator,
    challenge_header,
    settlement_header,
)
from x402.http.utils import encode_payment_response_header
from x402.schemas import SettleResponse

from procuregraph.infrastructure.rails.x402.outcome import (
    PaymentFailed,
    PaymentSucceeded,
    PaymentUnknown,
)
from procuregraph.infrastructure.rails.x402.payload import PaymentCall, PreparedPayload
from procuregraph.infrastructure.rails.x402.payment import X402PaymentEngine


class FailingSigner:
    def sign(self, _challenge, _payment_id: str) -> bytes:
        raise ValueError("wallet refused")


class RacingStore(MemoryStore):
    async def persist_first(
        self, _idempotency_key: str, prepared: PreparedPayload
    ) -> PreparedPayload:
        return PreparedPayload(
            prepared.payment_id,
            "different-digest",
            prepared.signature_header,
            prepared.amount_minor,
        )


@pytest.mark.asyncio
async def test_sign_retry_persists_first_and_reuses_exact_bytes(
    respx_mock, store: MemoryStore, signer: RecordingSigner, request_body
) -> None:
    paid_headers: list[bytes] = []

    def provider(request: httpx.Request) -> httpx.Response:
        signature = request.headers.get("PAYMENT-SIGNATURE")
        if signature is None:
            return httpx.Response(402, headers={"PAYMENT-REQUIRED": challenge_header()})
        assert store.events == ["persist"]
        paid_headers.append(signature.encode("ascii"))
        return httpx.Response(
            200,
            headers={"PAYMENT-RESPONSE": settlement_header()},
            json={"quality_bp": 9500},
        )

    route = respx_mock.post("https://provider.test/benchmark").mock(side_effect=provider)
    async with httpx.AsyncClient() as http:
        engine = X402PaymentEngine(http, signer, store, StubIdGenerator())
        call = PaymentCall("https://provider.test/benchmark", 1, "USD", request_body)
        first = await engine.pay(call, "operation-1")
        second = await engine.pay(call, "operation-1")

    assert isinstance(first, PaymentSucceeded)
    assert first.tx_hash == TX_HASH
    assert first.amount_minor == 1
    assert first.provider_payload == {"quality_bp": 9500}
    assert second == first
    assert signer.calls == 1
    assert paid_headers[0] == paid_headers[1]
    assert route.call_count == 3
    assert store.values["operation-1"].settlement_tx_hash == TX_HASH


@pytest.mark.asyncio
async def test_paid_timeout_is_unknown_not_a_false_failure(
    respx_mock, store: MemoryStore, signer: RecordingSigner
) -> None:
    respx_mock.post("https://provider.test/benchmark").mock(
        side_effect=[
            httpx.Response(402, headers={"PAYMENT-REQUIRED": challenge_header()}),
            httpx.ReadTimeout("settlement response lost"),
        ]
    )
    async with httpx.AsyncClient() as http:
        outcome = await X402PaymentEngine(http, signer, store, StubIdGenerator()).pay(
            PaymentCall("https://provider.test/benchmark", 1, "USD", {}), "timeout"
        )

    assert outcome == PaymentUnknown(
        payment_id="pay_12345678-1234-5678-1234-567812345678",
        reason="paid request outcome is unknown",
    )


@pytest.mark.asyncio
async def test_unsigned_timeout_is_a_retryable_request_failure(
    respx_mock, store: MemoryStore, signer: RecordingSigner
) -> None:
    respx_mock.post("https://provider.test/benchmark").mock(
        side_effect=httpx.ConnectTimeout("offline")
    )
    async with httpx.AsyncClient() as http:
        outcome = await X402PaymentEngine(http, signer, store, StubIdGenerator()).pay(
            PaymentCall("https://provider.test/benchmark", 1, "USD", {}), "offline"
        )

    assert outcome == PaymentFailed("request", "provider request failed", True, False)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("response", "stage"),
    [
        (httpx.Response(200, json={}), "challenge"),
        (httpx.Response(402), "challenge"),
        (httpx.Response(402, headers={"PAYMENT-REQUIRED": "bad"}), "challenge"),
        (
            httpx.Response(402, headers={"PAYMENT-REQUIRED": challenge_header(amount="20000")}),
            "budget",
        ),
    ],
)
async def test_rejects_invalid_or_over_budget_challenges(
    respx_mock,
    store: MemoryStore,
    signer: RecordingSigner,
    response: httpx.Response,
    stage: str,
) -> None:
    respx_mock.post("https://provider.test/benchmark").mock(return_value=response)
    async with httpx.AsyncClient() as http:
        outcome = await X402PaymentEngine(http, signer, store, StubIdGenerator()).pay(
            PaymentCall("https://provider.test/benchmark", 1, "USD", {}), stage
        )

    assert isinstance(outcome, PaymentFailed)
    assert outcome.stage == stage
    assert signer.calls == 0


@pytest.mark.asyncio
async def test_rejects_non_usd_call_before_io(store: MemoryStore, signer: RecordingSigner) -> None:
    async with httpx.AsyncClient() as http:
        outcome = await X402PaymentEngine(http, signer, store, StubIdGenerator()).pay(
            PaymentCall("https://provider.test/benchmark", 1, "EUR", {}), "currency"
        )

    assert outcome == PaymentFailed("request", "x402 exact requires USD", False, False)


@pytest.mark.asyncio
async def test_signature_error_is_typed(respx_mock, store: MemoryStore) -> None:
    respx_mock.post("https://provider.test/benchmark").mock(
        return_value=httpx.Response(402, headers={"PAYMENT-REQUIRED": challenge_header()})
    )
    async with httpx.AsyncClient() as http:
        outcome = await X402PaymentEngine(http, FailingSigner(), store, StubIdGenerator()).pay(
            PaymentCall("https://provider.test/benchmark", 1, "USD", {}), "signature"
        )

    assert outcome == PaymentFailed("signature", "wallet refused", False, False)


@pytest.mark.asyncio
async def test_concurrent_first_writer_with_different_digest_is_rejected(respx_mock) -> None:
    store = RacingStore()
    respx_mock.post("https://provider.test/benchmark").mock(
        return_value=httpx.Response(402, headers={"PAYMENT-REQUIRED": challenge_header()})
    )
    async with httpx.AsyncClient() as http:
        outcome = await X402PaymentEngine(http, RecordingSigner(), store, StubIdGenerator()).pay(
            PaymentCall("https://provider.test/benchmark", 1, "USD", {}), "race"
        )

    assert outcome == PaymentFailed("replay", "idempotency key payload mismatch", False, False)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("paid_response", "expected_type", "stage"),
    [
        (httpx.Response(409), PaymentFailed, "replay"),
        (httpx.Response(402), PaymentFailed, "payment"),
        (httpx.Response(503), PaymentUnknown, None),
        (httpx.Response(200, json={}), PaymentUnknown, None),
        (
            httpx.Response(200, headers={"PAYMENT-RESPONSE": "bad"}, json={}),
            PaymentUnknown,
            None,
        ),
        (
            httpx.Response(
                200,
                headers={"PAYMENT-RESPONSE": settlement_header(success=False)},
                json={},
            ),
            PaymentFailed,
            "settlement",
        ),
    ],
)
async def test_typed_paid_response_outcomes(
    respx_mock,
    store: MemoryStore,
    paid_response: httpx.Response,
    expected_type: type,
    stage: str | None,
) -> None:
    signer = RecordingSigner()
    respx_mock.post("https://provider.test/benchmark").mock(
        side_effect=[
            httpx.Response(402, headers={"PAYMENT-REQUIRED": challenge_header()}),
            paid_response,
        ]
    )
    async with httpx.AsyncClient() as http:
        outcome = await X402PaymentEngine(http, signer, store, StubIdGenerator()).pay(
            PaymentCall("https://provider.test/benchmark", 1, "USD", {}), "response"
        )

    assert isinstance(outcome, expected_type)
    if stage is not None:
        assert outcome.stage == stage


@pytest.mark.asyncio
async def test_existing_payload_with_changed_request_is_replay_conflict(
    respx_mock, store: MemoryStore, signer: RecordingSigner
) -> None:
    respx_mock.post("https://provider.test/benchmark").mock(
        side_effect=[
            httpx.Response(402, headers={"PAYMENT-REQUIRED": challenge_header()}),
            httpx.Response(
                200,
                headers={"PAYMENT-RESPONSE": settlement_header()},
                json={},
            ),
        ]
    )
    async with httpx.AsyncClient() as http:
        engine = X402PaymentEngine(http, signer, store, StubIdGenerator())
        await engine.pay(PaymentCall("https://provider.test/benchmark", 1, "USD", {}), "same")
        outcome = await engine.pay(
            PaymentCall("https://provider.test/benchmark", 1, "USD", {"changed": "yes"}),
            "same",
        )

    assert outcome == PaymentFailed("replay", "idempotency key payload mismatch", False, False)


@pytest.mark.asyncio
async def test_non_object_provider_json_is_wrapped(respx_mock, store: MemoryStore) -> None:
    respx_mock.post("https://provider.test/benchmark").mock(
        side_effect=[
            httpx.Response(402, headers={"PAYMENT-REQUIRED": challenge_header()}),
            httpx.Response(
                200,
                headers={"PAYMENT-RESPONSE": settlement_header()},
                json=["sample"],
            ),
        ]
    )
    async with httpx.AsyncClient() as http:
        outcome = await X402PaymentEngine(http, RecordingSigner(), store, StubIdGenerator()).pay(
            PaymentCall("https://provider.test/benchmark", 1, "USD", {}), "list"
        )

    assert isinstance(outcome, PaymentSucceeded)
    assert outcome.provider_payload == {"value": ["sample"]}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("network", "amount"),
    [("eip155:1", "10000"), ("eip155:10143", "20000")],
)
async def test_settlement_terms_mismatch_is_unknown(
    respx_mock, store: MemoryStore, network: str, amount: str
) -> None:
    mismatched = encode_payment_response_header(
        SettleResponse(
            success=True,
            transaction=TX_HASH,
            network=network,
            amount=amount,
        )
    )
    respx_mock.post("https://provider.test/benchmark").mock(
        side_effect=[
            httpx.Response(402, headers={"PAYMENT-REQUIRED": challenge_header()}),
            httpx.Response(200, headers={"PAYMENT-RESPONSE": mismatched}, json={}),
        ]
    )
    async with httpx.AsyncClient() as http:
        outcome = await X402PaymentEngine(http, RecordingSigner(), store, StubIdGenerator()).pay(
            PaymentCall("https://provider.test/benchmark", 1, "USD", {}), "mismatch"
        )

    assert isinstance(outcome, PaymentUnknown)
