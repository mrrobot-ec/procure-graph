"""Deterministic MockRainCardIssuer implementing the normative Rain research contract."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace

from procuregraph.domain.payment.credential import CredentialState
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.id_generator import IdGenerator
from procuregraph.infrastructure.rails.rain.decision import (
    AuthorizationFacts,
    AuthorizationRequest,
    decide_authorization,
)
from procuregraph.infrastructure.rails.rain.errors import (
    IdempotencyConflictError,
    InvalidCardStateError,
    MissingIdempotencyKeyError,
)
from procuregraph.infrastructure.rails.rain.mapper import RainMapper
from procuregraph.infrastructure.rails.rain.store import (
    AuthorizationState,
    CardLimit,
    CardRecord,
    IssueReplay,
    MerchantScope,
    MockRainStore,
    TransactionRecord,
)
from procuregraph.infrastructure.rails.rain.webhook import (
    MockRainWebhook,
    SignedWebhook,
    WebhookKind,
)


@dataclass(frozen=True, slots=True)
class IssueCardCommand:
    """Mock issuer input matching the scoped fields in research/01 §4."""

    user_id: str
    limit: CardLimit
    scope: MerchantScope
    display_name: str | None
    idempotency_key: str | None


@dataclass(frozen=True, slots=True)
class MockBalance:
    """Computed mock balance using the verified cent-denominated field set."""

    credit_limit: int
    pending_charges: int
    posted_charges: int
    balance_due: int
    spending_power: int


class MockRainCardIssuer:
    """Issue scoped cards and simulate Rain decisions with deterministic state."""

    def __init__(
        self,
        store: MockRainStore,
        webhook: MockRainWebhook,
        ids: IdGenerator,
        clock: Clock,
    ) -> None:
        self._store = store
        self._mapper = RainMapper()
        self._webhook = webhook
        self._ids = ids
        self._clock = clock
        self._webhook_deliveries: list[SignedWebhook] = []

    @property
    def webhook_deliveries(self) -> tuple[SignedWebhook, ...]:
        return tuple(self._webhook_deliveries)

    async def issue_card(self, command: IssueCardCommand) -> CardRecord:
        """Issue or replay exactly one card for the mandatory idempotency key."""
        key = _required_key(command.idempotency_key)
        fingerprint = _issue_fingerprint(command)
        replay = self._store.issue_replay(key)
        if replay is not None:
            if replay.request_fingerprint != fingerprint:
                raise IdempotencyConflictError("issue key was reused with a different request")
            return self._store.card(replay.card_id)
        card = self._new_card(command)
        self._store.record_issue(key, IssueReplay(fingerprint, card.id), card)
        self._emit(WebhookKind.CARD_CREATED, self._mapper.card(card))
        return card

    async def find_card_by_issue_key(self, idempotency_key: str) -> CardRecord | None:
        """Return the card a prior issue claim created, or None when it never landed."""
        replay = self._store.issue_replay(idempotency_key)
        return self._store.card(replay.card_id) if replay is not None else None

    async def get_card(self, card_id: str) -> CardRecord:
        """Return one internal card record."""
        return self._store.card(card_id)

    async def freeze_card(self, card_id: str, idempotency_key: str | None) -> CardRecord:
        """Lock a card through one keyed idempotent mutation."""
        key = _required_key(idempotency_key)
        card = self._store.card(card_id)
        if card.state is CredentialState.RETIRED:
            raise InvalidCardStateError("retired card cannot be frozen")
        if not self._store.claim_mutation("freeze", key, card_id):
            return card
        frozen = replace(card, state=CredentialState.LOCKED)
        self._store.replace_card(frozen)
        self._emit(WebhookKind.CARD_UPDATED, self._mapper.card(frozen))
        return frozen

    async def retire_card(self, card_id: str, idempotency_key: str | None) -> CardRecord:
        """Cancel a card through one keyed idempotent mutation."""
        key = _required_key(idempotency_key)
        card = self._store.card(card_id)
        if not self._store.claim_mutation("retire", key, card_id):
            return card
        retired = replace(card, state=CredentialState.RETIRED)
        self._store.replace_card(retired)
        self._emit(WebhookKind.CARD_UPDATED, self._mapper.card(retired))
        return retired

    async def get_card_secrets(self, card_id: str) -> tuple[str, str]:
        """Return deterministic test-only PAN/CVC; application ports never expose them."""
        card = self._store.card(card_id)
        return f"424242424242{card.last4}", "123"

    async def list_transactions(
        self, card_id: str, state: AuthorizationState | None = None
    ) -> tuple[TransactionRecord, ...]:
        """Query every approved or declined authorization for one card."""
        return self._store.list_transactions(card_id, state)

    async def simulate_authorization(self, request: AuthorizationRequest) -> TransactionRecord:
        """Apply the exact six-check first-hit decision order and append the result."""
        card = self._store.card(request.card_id)
        prior = self._store.list_transactions(request.card_id)
        reason = decide_authorization(AuthorizationFacts(card, request, prior, self._clock.now()))
        state = AuthorizationState.AUTHORIZED if reason is None else AuthorizationState.REJECTED
        transaction = TransactionRecord(
            id=f"tx-{self._ids.new_id()}",
            card_id=card.id,
            amount_cents=request.amount_cents,
            currency="USD",
            merchant_name=request.merchant_name,
            merchant_category_code=request.mcc,
            merchant_id=request.merchant_id,
            state=state,
            declined_reason=reason,
            authorized_at=self._clock.now(),
            posted_at=None,
        )
        self._store.append_transaction(transaction)
        self._emit(WebhookKind.TRANSACTION_CREATED, self._mapper.transaction(transaction))
        return transaction

    async def complete_transaction(self, transaction_id: str) -> TransactionRecord:
        """Post an approved authorization and emit transaction/updated."""
        transaction = self._store.transaction(transaction_id)
        if transaction.state is not AuthorizationState.AUTHORIZED:
            raise InvalidCardStateError("only an authorized transaction can complete")
        completed = replace(
            transaction, state=AuthorizationState.SETTLED, posted_at=self._clock.now()
        )
        self._store.replace_transaction(completed)
        self._emit(WebhookKind.TRANSACTION_UPDATED, self._mapper.transaction(completed))
        return completed

    async def reverse_transaction(
        self, transaction_id: str, idempotency_key: str | None
    ) -> TransactionRecord:
        """Release an open authorization through one keyed mutation."""
        key = _required_key(idempotency_key)
        transaction = self._store.transaction(transaction_id)
        if transaction.state is AuthorizationState.REVERSED:
            return transaction
        if transaction.state is not AuthorizationState.AUTHORIZED:
            raise InvalidCardStateError("only an authorized transaction can reverse")
        self._store.claim_mutation("reverse", key, transaction_id)
        reversed_transaction = replace(transaction, state=AuthorizationState.REVERSED)
        self._store.replace_transaction(reversed_transaction)
        self._emit(
            WebhookKind.TRANSACTION_UPDATED,
            self._mapper.transaction(reversed_transaction),
        )
        return reversed_transaction

    async def refund_transaction(
        self, transaction_id: str, idempotency_key: str | None
    ) -> TransactionRecord:
        """Refund a posted transaction through one keyed mutation."""
        key = _required_key(idempotency_key)
        transaction = self._store.transaction(transaction_id)
        if transaction.state is AuthorizationState.REFUNDED:
            return transaction
        if transaction.state is not AuthorizationState.SETTLED:
            raise InvalidCardStateError("only a settled transaction can refund")
        self._store.claim_mutation("refund", key, transaction_id)
        refunded = replace(transaction, state=AuthorizationState.REFUNDED)
        self._store.replace_transaction(refunded)
        self._emit(WebhookKind.TRANSACTION_UPDATED, self._mapper.transaction(refunded))
        return refunded

    async def get_balance(self) -> MockBalance:
        """Compute the verified balance fields from cards and stored transactions."""
        credit_limit = sum(card.limit.amount_cents for card in self._store.all_cards())
        transactions = self._store.all_transactions()
        pending = sum(
            transaction.amount_cents
            for transaction in transactions
            if transaction.state is AuthorizationState.AUTHORIZED
        )
        posted = sum(
            transaction.amount_cents
            for transaction in transactions
            if transaction.state is AuthorizationState.SETTLED
        )
        due = pending + posted
        return MockBalance(credit_limit, pending, posted, due, credit_limit - due)

    def _new_card(self, command: IssueCardCommand) -> CardRecord:
        card_uuid = self._ids.new_id()
        expiry = command.scope.expires_at or self._clock.now()
        return CardRecord(
            id=f"card-{card_uuid}",
            user_id=command.user_id,
            state=CredentialState.ACTIVE,
            limit=command.limit,
            scope=command.scope,
            display_name=command.display_name,
            last4=f"{card_uuid.int % 10_000:04d}",
            expiration_month=expiry.strftime("%m"),
            expiration_year=expiry.strftime("%Y"),
        )

    def _emit(self, kind: WebhookKind, resource: dict[str, object]) -> None:
        self._webhook_deliveries.append(self._webhook.emit(kind, resource))


def _required_key(value: str | None) -> str:
    if value is None or not value.strip():
        raise MissingIdempotencyKeyError("Rain card mutation requires an idempotency key")
    return value


def _issue_fingerprint(command: IssueCardCommand) -> str:
    canonical = json.dumps(
        {
            "display_name": command.display_name,
            "limit": {"amount_cents": command.limit.amount_cents, "mode": command.limit.mode},
            "scope": {
                "allowed_mccs": command.scope.allowed_mccs,
                "expires_at": (
                    command.scope.expires_at.isoformat()
                    if command.scope.expires_at is not None
                    else None
                ),
                "merchant_id": command.scope.merchant_id,
                "merchant_name": command.scope.merchant_name,
                "single_use": command.scope.single_use,
            },
            "user_id": command.user_id,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return hashlib.sha256(canonical).hexdigest()
