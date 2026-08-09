"""In-memory card, idempotency, and transaction state for the Rain mock."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from procuregraph.domain.payment.credential import CredentialState
from procuregraph.infrastructure.rails.rain.errors import (
    CardNotFoundError,
    IdempotencyConflictError,
    TransactionNotFoundError,
)


class LimitMode(StrEnum):
    """Internal limit semantics; mapper.py owns Rain's wire vocabulary."""

    PER_AUTHORIZATION = "per_authorization"
    ALL_TIME = "all_time"


class AuthorizationState(StrEnum):
    """Internal transaction lifecycle independent from Rain wire strings."""

    AUTHORIZED = "authorized"
    SETTLED = "settled"
    REJECTED = "rejected"
    REVERSED = "reversed"
    REFUNDED = "refunded"


@dataclass(frozen=True, slots=True)
class CardLimit:
    """A cent-denominated authorization or lifetime ceiling."""

    amount_cents: int
    mode: LimitMode


@dataclass(frozen=True, slots=True)
class MerchantScope:
    """The deterministic merchant, MCC, use-count, and expiry restrictions."""

    merchant_id: str | None
    merchant_name: str | None
    allowed_mccs: tuple[str, ...]
    single_use: bool
    expires_at: datetime | None


@dataclass(frozen=True, slots=True)
class CardRecord:
    """Internal credential record; Rain status strings never enter this object."""

    id: str
    user_id: str
    state: CredentialState
    limit: CardLimit
    scope: MerchantScope
    display_name: str | None
    last4: str
    expiration_month: str
    expiration_year: str


@dataclass(frozen=True, slots=True)
class TransactionRecord:
    """One approved or declined mock authorization stored for card queries."""

    id: str
    card_id: str
    amount_cents: int
    currency: str
    merchant_name: str
    merchant_category_code: str
    merchant_id: str | None
    state: AuthorizationState
    declined_reason: str | None
    authorized_at: datetime
    posted_at: datetime | None


@dataclass(frozen=True, slots=True)
class IssueReplay:
    """The canonical card and request fingerprint for one issue key."""

    request_fingerprint: str
    card_id: str


class MockRainStore:
    """Own process-local mock state while preserving first-key-wins invariants."""

    def __init__(self) -> None:
        self._cards: dict[str, CardRecord] = {}
        self._issues: dict[str, IssueReplay] = {}
        self._mutations: dict[tuple[str, str], str] = {}
        self._transactions: dict[str, TransactionRecord] = {}
        self._card_transactions: dict[str, list[str]] = {}

    def issue_replay(self, key: str) -> IssueReplay | None:
        return self._issues.get(key)

    def record_issue(self, key: str, replay: IssueReplay, card: CardRecord) -> None:
        self._issues[key] = replay
        self._cards[card.id] = card
        self._card_transactions[card.id] = []

    def card(self, card_id: str) -> CardRecord:
        try:
            return self._cards[card_id]
        except KeyError as error:
            raise CardNotFoundError(card_id) from error

    def replace_card(self, card: CardRecord) -> None:
        self.card(card.id)
        self._cards[card.id] = card

    def claim_mutation(self, operation: str, key: str, card_id: str) -> bool:
        identity = (operation, key)
        previous = self._mutations.get(identity)
        if previous is None:
            self._mutations[identity] = card_id
            return True
        if previous != card_id:
            raise IdempotencyConflictError(f"{operation} key already names another card")
        return False

    def append_transaction(self, transaction: TransactionRecord) -> None:
        self.card(transaction.card_id)
        self._transactions[transaction.id] = transaction
        self._card_transactions[transaction.card_id].append(transaction.id)

    def transaction(self, transaction_id: str) -> TransactionRecord:
        try:
            return self._transactions[transaction_id]
        except KeyError as error:
            raise TransactionNotFoundError(transaction_id) from error

    def replace_transaction(self, transaction: TransactionRecord) -> None:
        self.transaction(transaction.id)
        self._transactions[transaction.id] = transaction

    def list_transactions(
        self, card_id: str, state: AuthorizationState | None = None
    ) -> tuple[TransactionRecord, ...]:
        self.card(card_id)
        records = tuple(
            self._transactions[transaction_id]
            for transaction_id in self._card_transactions[card_id]
        )
        if state is None:
            return records
        return tuple(record for record in records if record.state is state)

    def all_transactions(self) -> tuple[TransactionRecord, ...]:
        return tuple(self._transactions.values())

    def all_cards(self) -> tuple[CardRecord, ...]:
        return tuple(self._cards.values())
