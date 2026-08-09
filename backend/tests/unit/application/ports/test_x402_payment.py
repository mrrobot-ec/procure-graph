"""X402PaymentPort: paid call receipts and typed failures."""

from procuregraph.application.ports.x402_payment import (
    PaymentFailure,
    PaymentRequest,
    Receipt,
    X402PaymentPort,
)
from procuregraph.domain.shared.money import Money
from tests.unit.application.fakes import FakeX402Payment, Stores


async def test_the_fake_satisfies_the_protocol(stores: Stores) -> None:
    receipt = Receipt(amount=Money(5, "USD"), tx_hash="0xa", payload={"quality_bp": 9800})
    port: X402PaymentPort = FakeX402Payment(stores, receipt)
    outcome = await port.pay(
        PaymentRequest(
            endpoint_url="https://exactflow.example/run",
            max_amount=Money(5, "USD"),
            body={},
        ),
        idempotency_key="audition:t-1",
    )
    assert outcome == receipt
    assert stores.call_log == ["x402.pay"]


def test_failures_are_typed_data() -> None:
    failure = PaymentFailure(
        stage="settle", reason="timeout", retryable=True, payment_consumed=True
    )
    assert failure.retryable
    assert failure.payment_consumed
