"""Explicit, query-verified reversal and refund boundary for card rails."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from procuregraph.domain.shared.money import Money


class CardRollbackState(StrEnum):
    NOT_FOUND = "not_found"
    DECLINED = "declined"
    PENDING = "pending"
    SETTLED = "settled"
    REVERSED = "reversed"
    REFUNDED = "refunded"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class CardRollbackQuery:
    card_ref: str
    transaction_id: str | None
    merchant_id: str
    amount: Money


@dataclass(frozen=True, slots=True)
class CardRollbackRequest:
    query: CardRollbackQuery
    idempotency_key: str


@dataclass(frozen=True, slots=True)
class CardRollbackResult:
    state: CardRollbackState
    transaction_id: str | None
    provider_response: Mapping[str, object] | None = None


class CardRollbackPort(Protocol):
    """Inspect and mutate only the proposal transaction named by the request."""

    async def inspect(self, query: CardRollbackQuery) -> CardRollbackResult: ...

    async def reverse(self, request: CardRollbackRequest) -> CardRollbackResult: ...

    async def refund(self, request: CardRollbackRequest) -> CardRollbackResult: ...
