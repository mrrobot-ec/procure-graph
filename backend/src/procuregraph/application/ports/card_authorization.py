"""Issuer-neutral authorization capability used by payment and proof consumers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from procuregraph.domain.shared.money import Money


@dataclass(frozen=True, slots=True)
class CardAuthorizationRequest:
    card_ref: str
    merchant_id: str
    amount: Money
    idempotency_key: str


@dataclass(frozen=True, slots=True)
class CardAuthorizationResult:
    approved: bool
    auth_id: str | None
    declined_reason: str | None
    raw_authorization: str | None = None
    raw_settlement: str | None = None


class CardAuthorizationPort(Protocol):
    """Attempt one idempotently named card authorization."""

    async def authorize(self, request: CardAuthorizationRequest) -> CardAuthorizationResult: ...
