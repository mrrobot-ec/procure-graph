"""Typed x402 payment outcomes, including non-failure uncertainty."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class PaymentSucceeded:
    """A paid provider response with settlement evidence."""

    payment_id: str
    amount_minor: int
    tx_hash: str
    provider_payload: Mapping[str, object]


@dataclass(frozen=True)
class PaymentFailed:
    """A proven failure that is safe for deterministic policy handling."""

    stage: str
    reason: str
    retryable: bool
    payment_consumed: bool


@dataclass(frozen=True)
class PaymentUnknown:
    """An ambiguous paid-call outcome that must be reconciled, never retried blindly."""

    payment_id: str
    reason: str


type PaymentOutcome = PaymentSucceeded | PaymentFailed | PaymentUnknown
