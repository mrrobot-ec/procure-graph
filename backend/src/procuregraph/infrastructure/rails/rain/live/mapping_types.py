"""Shared transport and response value objects for live Rain mapping."""

from __future__ import annotations

from dataclasses import dataclass

from procuregraph.application.ports.card_transactions_query import CardAuthStatus


@dataclass(frozen=True, slots=True)
class RainHttpRequest:
    method: str
    path: str
    query: dict[str, str | int] | None = None
    payload: dict[str, object] | None = None
    headers: dict[str, str] | None = None


@dataclass(frozen=True, slots=True)
class RainBalance:
    credit_limit: int
    pending_charges: int
    posted_charges: int
    balance_due: int
    spending_power: int


@dataclass(frozen=True, slots=True)
class RainAuthorization:
    auth_id: str
    merchant_id: str
    amount_minor: int
    status: CardAuthStatus
    declined_reason: str | None
    refund_method: str | None = None
    idempotency_key: str | None = None


@dataclass(frozen=True, slots=True)
class RainSimulationResult:
    transaction_id: str
    status: str
    declined_reason: str | None
    completion_reason: str | None = None


__all__ = [
    "RainAuthorization",
    "RainBalance",
    "RainHttpRequest",
    "RainSimulationResult",
]
