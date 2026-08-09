"""MockRainStore persistence invariants and missing-record failures."""

from dataclasses import replace

import pytest

from procuregraph.infrastructure.rails.rain.errors import (
    CardNotFoundError,
    IdempotencyConflictError,
    TransactionNotFoundError,
)
from procuregraph.infrastructure.rails.rain.store import (
    AuthorizationState,
    IssueReplay,
    MockRainStore,
)

from .test_decision import card, prior


def test_card_and_issue_records_round_trip() -> None:
    store = MockRainStore()
    record = card()
    replay = IssueReplay("fingerprint", record.id)

    assert store.issue_replay("issue") is None
    store.record_issue("issue", replay, record)

    assert store.issue_replay("issue") == replay
    assert store.card(record.id) == record
    assert store.all_cards() == (record,)


def test_missing_card_and_transaction_raise_typed_errors() -> None:
    store = MockRainStore()
    with pytest.raises(CardNotFoundError):
        store.card("missing")
    with pytest.raises(TransactionNotFoundError):
        store.transaction("missing")
    with pytest.raises(CardNotFoundError):
        store.replace_card(card())
    with pytest.raises(CardNotFoundError):
        store.append_transaction(prior())


def test_mutation_claim_replays_only_for_the_same_card() -> None:
    store = MockRainStore()

    assert store.claim_mutation("freeze", "key", "card-a") is True
    assert store.claim_mutation("freeze", "key", "card-a") is False
    with pytest.raises(IdempotencyConflictError):
        store.claim_mutation("freeze", "key", "card-b")


def test_transaction_append_replace_and_filters() -> None:
    store = MockRainStore()
    store.record_issue("issue", IssueReplay("hash", card().id), card())
    authorized = prior(AuthorizationState.AUTHORIZED)
    settled = replace(
        prior(AuthorizationState.SETTLED), id="tx-settled", posted_at=prior().authorized_at
    )

    store.append_transaction(authorized)
    store.append_transaction(settled)
    replaced = replace(authorized, state=AuthorizationState.SETTLED)
    store.replace_transaction(replaced)

    assert store.transaction(authorized.id) == replaced
    assert store.list_transactions(card().id) == (replaced, settled)
    assert store.list_transactions(card().id, AuthorizationState.AUTHORIZED) == ()
    assert store.list_transactions(card().id, AuthorizationState.SETTLED) == (
        replaced,
        settled,
    )
    assert store.all_transactions() == (replaced, settled)


def test_replace_missing_transaction_raises() -> None:
    store = MockRainStore()
    with pytest.raises(TransactionNotFoundError):
        store.replace_transaction(prior())
