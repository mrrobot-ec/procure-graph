from procuregraph.infrastructure.rails.x402.outcome import (
    PaymentFailed,
    PaymentSucceeded,
    PaymentUnknown,
)


def test_outcomes_keep_failure_and_uncertainty_distinct() -> None:
    success = PaymentSucceeded("pay_1", 1, "0xtx", {"result": "ok"})
    failure = PaymentFailed("payment", "rejected", False, False)
    unknown = PaymentUnknown("pay_1", "response lost")

    assert success.amount_minor == 1
    assert failure.payment_consumed is False
    assert unknown.payment_id == success.payment_id
    assert not isinstance(unknown, PaymentFailed)
