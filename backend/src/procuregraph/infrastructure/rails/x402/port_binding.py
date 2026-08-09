"""Thin application-port binding for the internal x402 engines."""

from __future__ import annotations

from typing import Protocol

from procuregraph.application.ports.x402_payment import (
    PaymentFailure,
    PaymentRequest,
    Receipt,
)
from procuregraph.application.ports.x402_status import (
    SettlementReport,
    SettlementStatus,
)
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.rails.x402.outcome import (
    PaymentFailed,
    PaymentOutcome,
    PaymentSucceeded,
)
from procuregraph.infrastructure.rails.x402.payload import PaymentCall
from procuregraph.infrastructure.rails.x402.status import SettlementResult


class _PaymentEngine(Protocol):
    async def pay(self, call: PaymentCall, idempotency_key: str) -> PaymentOutcome: ...


class _StatusEngine(Protocol):
    async def query(self, idempotency_key: str) -> SettlementResult: ...


class X402RailAdapter:
    """Implements the payment and reconciliation ports without leaking SDK types."""

    def __init__(self, payment: _PaymentEngine, status: _StatusEngine) -> None:
        self._payment = payment
        self._status = status

    async def pay(self, request: PaymentRequest, idempotency_key: str) -> Receipt | PaymentFailure:
        """Map the application request into the claim-safe x402 payment engine."""
        outcome = await self._payment.pay(
            PaymentCall(
                endpoint_url=request.endpoint_url,
                max_amount_minor=request.max_amount.amount_minor,
                currency=request.max_amount.currency,
                body=request.body,
            ),
            idempotency_key,
        )
        if isinstance(outcome, PaymentSucceeded):
            return Receipt(
                amount=Money(outcome.amount_minor, "USD"),
                tx_hash=outcome.tx_hash,
                payload=outcome.provider_payload,
            )
        if isinstance(outcome, PaymentFailed):
            return PaymentFailure(
                stage=outcome.stage,
                reason=outcome.reason,
                retryable=outcome.retryable,
                payment_consumed=outcome.payment_consumed,
            )
        return PaymentFailure(
            stage="settlement_unknown",
            reason=outcome.reason,
            retryable=False,
            payment_consumed=True,
        )

    async def query_settlement(self, idempotency_key: str) -> SettlementReport:
        """Map internal three-state reconciliation to the application status port."""
        result = await self._status.query(idempotency_key)
        return SettlementReport(
            status=SettlementStatus(result.state.value),
            tx_hash=result.tx_hash,
            amount_minor=result.amount_minor,
        )
