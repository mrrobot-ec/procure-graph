"""X402StatusPort: reconciliation's need to query a payment's settlement status."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class SettlementStatus(StrEnum):
    SETTLED = "settled"
    FAILED = "failed"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class SettlementReport:
    """What the rail knows about a previously submitted payment."""

    status: SettlementStatus
    tx_hash: str | None
    amount_minor: int | None


class X402StatusPort(Protocol):
    """Queries settlement state by the idempotency key used at submission."""

    async def query_settlement(self, idempotency_key: str) -> SettlementReport:
        """Return the rail's view of the payment (never raises for unknown)."""
        ...
