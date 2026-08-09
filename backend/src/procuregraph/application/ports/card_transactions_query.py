"""CardTransactionsQueryPort: reconciliation's need to read card transactions."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class CardAuthStatus(StrEnum):
    """Issuer-neutral authorization lifecycle; adapters translate vendor values."""

    PENDING = "pending"
    SETTLED = "settled"
    DECLINED = "declined"
    REVERSED = "reversed"


@dataclass(frozen=True)
class CardTransaction:
    """One card transaction, already translated out of the issuer's vocabulary."""

    auth_id: str
    merchant_id: str
    amount_minor: int
    status: CardAuthStatus
    idempotency_key: str | None = None
    """Stable operation marker when the issuer exposes or echoes one."""


class CardTransactionsQueryPort(Protocol):
    """Reads an issued card's transactions during rail-status reconciliation."""

    async def list_transactions(
        self, card_ref: str, status: CardAuthStatus
    ) -> tuple[CardTransaction, ...]:
        """Return the card's transactions in the given lifecycle state."""
        ...
