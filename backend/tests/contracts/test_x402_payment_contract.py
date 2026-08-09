"""Shared x402 payment-port behavior for the fake and bound rail adapter rungs."""

import pytest

from procuregraph.application.ports.x402_payment import PaymentRequest, Receipt, X402PaymentPort
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.rails.x402.outcome import PaymentSucceeded
from procuregraph.infrastructure.rails.x402.port_binding import X402RailAdapter
from procuregraph.infrastructure.rails.x402.status import SettlementResult, SettlementState
from tests.unit.application.fakes import FakeX402Payment, Stores


class _PaymentEngine:
    async def pay(self, _call: object, _idempotency_key: str) -> PaymentSucceeded:
        return PaymentSucceeded("payment-contract", 5, "0xcontract", {"quality_bp": 9800})


class _StatusEngine:
    async def query(self, _idempotency_key: str) -> SettlementResult:
        return SettlementResult(SettlementState.SETTLED, "0xcontract", 5, None)


@pytest.fixture(params=("fake", "bound-adapter"))
def x402_payment(request: pytest.FixtureRequest) -> X402PaymentPort:
    if request.param == "fake":
        receipt = Receipt(Money(5, "USD"), "0xcontract", {"quality_bp": 9800})
        return FakeX402Payment(Stores(), receipt)
    return X402RailAdapter(_PaymentEngine(), _StatusEngine())


async def test_x402_rungs_preserve_receipt_and_replay_shape(
    x402_payment: X402PaymentPort,
) -> None:
    payment = PaymentRequest(
        endpoint_url="https://provider.test/audition",
        max_amount=Money(5, "USD"),
        body={"sample": "contract"},
    )

    first = await x402_payment.pay(payment, "contract-key")
    replay = await x402_payment.pay(payment, "contract-key")

    assert replay == first
    assert isinstance(first, Receipt)
    assert first.amount == Money(5, "USD")
    assert first.tx_hash == "0xcontract"
    assert first.payload == {"quality_bp": 9800}
