"""X402PaymentPort: paid machine-native calls (auditions and purchases) over x402."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from procuregraph.domain.shared.money import Money


@dataclass(frozen=True)
class PaymentRequest:
    """A paid call to a provider's production endpoint."""

    endpoint_url: str
    max_amount: Money
    body: Mapping[str, object]
    """The JSON body to POST once paid — audition tickets travel here."""


@dataclass(frozen=True)
class Receipt:
    """A settled x402 call: what was paid and what the provider returned."""

    amount: Money
    tx_hash: str | None
    payload: Mapping[str, object]


@dataclass(frozen=True)
class PaymentFailure:
    """An expected rail-level failure, typed as data (never an exception)."""

    stage: str
    reason: str
    retryable: bool
    payment_consumed: bool


class X402PaymentPort(Protocol):
    """Executes one paid x402 call; never re-signs on retry (same key = same payload)."""

    async def pay(self, request: PaymentRequest, idempotency_key: str) -> Receipt | PaymentFailure:
        """Pay and invoke; return the receipt or a typed failure."""
        ...
