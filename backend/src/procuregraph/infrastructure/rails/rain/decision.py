"""Pure first-hit authorization policy for the mock Rain issuer."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from procuregraph.domain.payment.credential import CredentialState
from procuregraph.infrastructure.rails.rain.store import (
    AuthorizationState,
    CardRecord,
    LimitMode,
    TransactionRecord,
)


class DeclineReason(StrEnum):
    """Opaque mock decline reasons in their normative precedence order."""

    CARD_INACTIVE = "card_inactive"
    CARD_EXPIRED = "card_expired"
    SINGLE_USE_EXHAUSTED = "single_use_exhausted"
    MERCHANT_NOT_ALLOWED = "merchant_not_allowed"
    MCC_NOT_ALLOWED = "mcc_not_allowed"
    OVER_LIMIT = "over_limit"


@dataclass(frozen=True, slots=True)
class AuthorizationRequest:
    """One detailed mock merchant authorization attempt."""

    card_id: str
    merchant_id: str
    merchant_name: str
    mcc: str
    amount_cents: int


@dataclass(frozen=True, slots=True)
class AuthorizationFacts:
    """All deterministic facts needed by the ordered decision table."""

    card: CardRecord
    request: AuthorizationRequest
    prior_transactions: tuple[TransactionRecord, ...]
    now: datetime


def decide_authorization(facts: AuthorizationFacts) -> DeclineReason | None:
    """Return the first decline reason, or None when all six checks pass."""
    if facts.card.state is not CredentialState.ACTIVE:
        reason = DeclineReason.CARD_INACTIVE
    elif facts.card.scope.expires_at is not None and facts.card.scope.expires_at < facts.now:
        reason = DeclineReason.CARD_EXPIRED
    elif facts.card.scope.single_use and any(
        _consumes_limit(transaction) for transaction in facts.prior_transactions
    ):
        reason = DeclineReason.SINGLE_USE_EXHAUSTED
    elif (
        facts.card.scope.merchant_id is not None
        and facts.card.scope.merchant_id != facts.request.merchant_id
    ):
        reason = DeclineReason.MERCHANT_NOT_ALLOWED
    elif facts.card.scope.allowed_mccs and facts.request.mcc not in facts.card.scope.allowed_mccs:
        reason = DeclineReason.MCC_NOT_ALLOWED
    elif facts.request.amount_cents > _remaining_limit(facts):
        reason = DeclineReason.OVER_LIMIT
    else:
        reason = None
    return reason


def _remaining_limit(facts: AuthorizationFacts) -> int:
    if facts.card.limit.mode is LimitMode.PER_AUTHORIZATION:
        return facts.card.limit.amount_cents
    consumed = sum(
        transaction.amount_cents
        for transaction in facts.prior_transactions
        if _consumes_limit(transaction)
    )
    return facts.card.limit.amount_cents - consumed


def _consumes_limit(transaction: TransactionRecord) -> bool:
    return transaction.state in {AuthorizationState.AUTHORIZED, AuthorizationState.SETTLED}
