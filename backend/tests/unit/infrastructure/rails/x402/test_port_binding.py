from __future__ import annotations

import pytest
from conftest import PAYMENT_ID, TX_HASH

from procuregraph.application.ports.x402_payment import (
    PaymentFailure,
    PaymentRequest,
    Receipt,
)
from procuregraph.application.ports.x402_status import SettlementStatus
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.rails.x402.outcome import (
    PaymentFailed,
    PaymentSucceeded,
    PaymentUnknown,
)
from procuregraph.infrastructure.rails.x402.port_binding import X402RailAdapter
from procuregraph.infrastructure.rails.x402.status import (
    SettlementResult,
    SettlementState,
)


class StubPaymentEngine:
    def __init__(self, outcome) -> None:
        self.outcome = outcome
        self.received = None

    async def pay(self, call, idempotency_key: str):
        self.received = (call, idempotency_key)
        return self.outcome


class StubStatusEngine:
    def __init__(self, result: SettlementResult) -> None:
        self.result = result

    async def query(self, _idempotency_key: str) -> SettlementResult:
        return self.result


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("outcome", "expected_type", "stage"),
    [
        (
            PaymentSucceeded(PAYMENT_ID, 1, TX_HASH, {"quality_bp": 9800}),
            Receipt,
            None,
        ),
        (
            PaymentFailed("payment", "rejected", False, False),
            PaymentFailure,
            "payment",
        ),
        (
            PaymentUnknown(PAYMENT_ID, "ambiguous"),
            PaymentFailure,
            "settlement_unknown",
        ),
    ],
)
async def test_payment_port_mapping(outcome, expected_type: type, stage: str | None) -> None:
    payment = StubPaymentEngine(outcome)
    status = StubStatusEngine(SettlementResult(SettlementState.UNKNOWN, None, None, None))
    adapter = X402RailAdapter(payment, status)
    request = PaymentRequest(
        endpoint_url="https://provider.test/benchmark",
        max_amount=Money(5, "USD"),
        body={"fixture": "a"},
    )

    result = await adapter.pay(request, "operation-key")

    assert isinstance(result, expected_type)
    if isinstance(result, Receipt):
        assert result.amount == Money(1, "USD")
        assert result.tx_hash == TX_HASH
        assert result.payload == {"quality_bp": 9800}
    else:
        assert result.stage == stage
    call, key = payment.received
    assert call.max_amount_minor == 5
    assert call.currency == "USD"
    assert key == "operation-key"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (SettlementState.SETTLED, SettlementStatus.SETTLED),
        (SettlementState.FAILED, SettlementStatus.FAILED),
        (SettlementState.UNKNOWN, SettlementStatus.UNKNOWN),
    ],
)
async def test_status_port_mapping(state: SettlementState, expected: SettlementStatus) -> None:
    payment = StubPaymentEngine(PaymentUnknown(PAYMENT_ID, "unused"))
    status = StubStatusEngine(SettlementResult(state, TX_HASH, 1, "https://explorer"))
    report = await X402RailAdapter(payment, status).query_settlement("operation-key")

    assert report.status is expected
    assert report.tx_hash == TX_HASH
    assert report.amount_minor == 1
