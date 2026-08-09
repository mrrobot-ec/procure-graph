"""MockRainCardIssuer behavior beyond the shared future-sandbox contract."""

import json
from dataclasses import replace
from datetime import timedelta

import pytest

from procuregraph.infrastructure.rails.rain.decision import (
    AuthorizationRequest,
    DeclineReason,
)
from procuregraph.infrastructure.rails.rain.errors import (
    IdempotencyConflictError,
    InvalidCardStateError,
    MissingIdempotencyKeyError,
)
from procuregraph.infrastructure.rails.rain.mock_issuer import IssueCardCommand, MockBalance
from procuregraph.infrastructure.rails.rain.store import AuthorizationState

from .conftest import NOW
from .rain_issuer_contract import RainIssuerContract


class TestMockRainCardIssuer(RainIssuerContract):
    """The in-memory issuer passes the adapter-neutral Rain contract unchanged."""


async def test_beat_five_sequence_obeys_decision_precedence(issuer, issue_command) -> None:
    card = await issuer.issue_card(issue_command)
    wrong_merchant = await issuer.simulate_authorization(
        AuthorizationRequest(card.id, "mock-giftcards", "GiftCardsNow", "5947", 9_700)
    )
    approved = await issuer.simulate_authorization(
        AuthorizationRequest(card.id, "mock-legacybatch", "LegacyBatch Inc", "5734", 1_200)
    )
    await issuer.retire_card(card.id, "retire-after-purchase")
    retired_retry = await issuer.simulate_authorization(
        AuthorizationRequest(card.id, "mock-legacybatch", "LegacyBatch Inc", "5734", 1_200)
    )

    assert wrong_merchant.declined_reason == DeclineReason.MERCHANT_NOT_ALLOWED
    assert approved.state is AuthorizationState.AUTHORIZED
    assert retired_retry.declined_reason == DeclineReason.CARD_INACTIVE


async def test_decline_does_not_exhaust_single_use_but_approval_does(issuer, issue_command) -> None:
    card = await issuer.issue_card(issue_command)
    declined = await issuer.simulate_authorization(
        AuthorizationRequest(card.id, "wrong", "Wrong", "5734", 1_200)
    )
    approved = await issuer.simulate_authorization(
        AuthorizationRequest(card.id, "mock-legacybatch", "LegacyBatch Inc", "5734", 1_200)
    )
    exhausted = await issuer.simulate_authorization(
        AuthorizationRequest(card.id, "mock-legacybatch", "LegacyBatch Inc", "5734", 1_200)
    )

    assert declined.state is AuthorizationState.REJECTED
    assert approved.state is AuthorizationState.AUTHORIZED
    assert exhausted.declined_reason == DeclineReason.SINGLE_USE_EXHAUSTED
    assert await issuer.list_transactions(card.id) == (declined, approved, exhausted)


async def test_completed_authorization_exhausts_single_use(issuer, issue_command) -> None:
    card = await issuer.issue_card(issue_command)
    approved = await issuer.simulate_authorization(
        AuthorizationRequest(card.id, "mock-legacybatch", "LegacyBatch Inc", "5734", 1_200)
    )
    completed = await issuer.complete_transaction(approved.id)
    exhausted = await issuer.simulate_authorization(
        AuthorizationRequest(card.id, "mock-legacybatch", "LegacyBatch Inc", "5734", 1_200)
    )

    assert completed.state is AuthorizationState.SETTLED
    assert await issuer.list_transactions(card.id, AuthorizationState.SETTLED) == (completed,)
    assert exhausted.declined_reason == DeclineReason.SINGLE_USE_EXHAUSTED


async def test_expiry_uses_injected_clock(issuer, issue_command, clock) -> None:
    card = await issuer.issue_card(issue_command)
    clock.current = NOW + timedelta(minutes=21)

    expired = await issuer.simulate_authorization(
        AuthorizationRequest(card.id, "mock-legacybatch", "LegacyBatch Inc", "5734", 1_200)
    )

    assert expired.declined_reason == DeclineReason.CARD_EXPIRED


async def test_all_required_webhook_kinds_are_emitted(issuer, issue_command) -> None:
    card = await issuer.issue_card(
        replace(issue_command, scope=replace(issue_command.scope, single_use=False))
    )
    transaction = await issuer.simulate_authorization(
        AuthorizationRequest(card.id, "mock-legacybatch", "LegacyBatch Inc", "5734", 200)
    )
    await issuer.complete_transaction(transaction.id)
    await issuer.freeze_card(card.id, "freeze")
    await issuer.retire_card(card.id, "retire")

    kinds = [
        f"{payload['resourceType']}/{payload['resourceAction']}"
        for payload in (json.loads(delivery.body) for delivery in issuer.webhook_deliveries)
    ]
    assert kinds == [
        "card/created",
        "transaction/created",
        "transaction/updated",
        "card/updated",
        "card/updated",
    ]


async def test_balance_and_test_secrets_are_deterministic(issuer, issue_command) -> None:
    scope = replace(issue_command.scope, single_use=False)
    card = await issuer.issue_card(replace(issue_command, scope=scope))
    posted = await issuer.simulate_authorization(
        AuthorizationRequest(card.id, "mock-legacybatch", "LegacyBatch Inc", "5734", 200)
    )
    await issuer.complete_transaction(posted.id)
    await issuer.simulate_authorization(
        AuthorizationRequest(card.id, "mock-legacybatch", "LegacyBatch Inc", "5734", 300)
    )

    balance = await issuer.get_balance()
    pan, cvc = await issuer.get_card_secrets(card.id)

    assert balance == MockBalance(1_200, 300, 200, 500, 700)
    assert pan.endswith(card.last4)
    assert len(pan) == 16
    assert cvc == "123"


async def test_none_expiry_and_empty_key_paths(issuer, issue_command) -> None:
    no_expiry: IssueCardCommand = replace(
        issue_command,
        scope=replace(issue_command.scope, expires_at=None),
        idempotency_key="no-expiry",
    )
    card = await issuer.issue_card(no_expiry)

    assert card.expiration_month == NOW.strftime("%m")
    with pytest.raises(MissingIdempotencyKeyError):
        await issuer.freeze_card(card.id, "   ")


async def test_mutation_key_cannot_name_another_card(issuer, issue_command) -> None:
    first = await issuer.issue_card(issue_command)
    second = await issuer.issue_card(replace(issue_command, idempotency_key="issue-2"))
    await issuer.freeze_card(first.id, "freeze-shared")

    with pytest.raises(IdempotencyConflictError):
        await issuer.freeze_card(second.id, "freeze-shared")


async def test_invalid_lifecycle_transitions_are_rejected(issuer, issue_command) -> None:
    card = await issuer.issue_card(issue_command)
    await issuer.retire_card(card.id, "retire")
    with pytest.raises(InvalidCardStateError):
        await issuer.freeze_card(card.id, "freeze-retired")

    other = await issuer.issue_card(replace(issue_command, idempotency_key="issue-other"))
    declined = await issuer.simulate_authorization(
        AuthorizationRequest(other.id, "wrong", "Wrong", "5734", 1_200)
    )
    with pytest.raises(InvalidCardStateError):
        await issuer.complete_transaction(declined.id)


async def test_reverse_and_refund_are_keyed_terminal_mutations(issuer, issue_command) -> None:
    scope = replace(issue_command.scope, single_use=False)
    card = await issuer.issue_card(replace(issue_command, scope=scope))
    first = await issuer.simulate_authorization(
        AuthorizationRequest(card.id, "mock-legacybatch", "LegacyBatch Inc", "5734", 100)
    )
    second = await issuer.simulate_authorization(
        AuthorizationRequest(card.id, "mock-legacybatch", "LegacyBatch Inc", "5734", 200)
    )

    reversed_first = await issuer.reverse_transaction(first.id, "reverse:shared")
    assert reversed_first.state is AuthorizationState.REVERSED
    assert await issuer.reverse_transaction(first.id, "reverse:shared") == reversed_first
    # A replay key cannot mutate a different transaction.
    with pytest.raises(IdempotencyConflictError):
        await issuer.reverse_transaction(second.id, "reverse:shared")
    with pytest.raises(MissingIdempotencyKeyError):
        await issuer.reverse_transaction(second.id, "")

    settled = await issuer.complete_transaction(second.id)
    refunded = await issuer.refund_transaction(settled.id, "refund:shared")
    assert refunded.state is AuthorizationState.REFUNDED
    assert await issuer.refund_transaction(settled.id, "refund:shared") == refunded

    third = await issuer.simulate_authorization(
        AuthorizationRequest(card.id, "mock-legacybatch", "LegacyBatch Inc", "5734", 300)
    )
    other_settled = await issuer.complete_transaction(third.id)
    with pytest.raises(IdempotencyConflictError):
        await issuer.refund_transaction(other_settled.id, "refund:shared")
    with pytest.raises(MissingIdempotencyKeyError):
        await issuer.refund_transaction(other_settled.id, "")


async def test_reverse_and_refund_reject_the_wrong_lifecycle_state(issuer, issue_command) -> None:
    scope = replace(issue_command.scope, single_use=False)
    card = await issuer.issue_card(replace(issue_command, scope=scope))
    pending = await issuer.simulate_authorization(
        AuthorizationRequest(card.id, "mock-legacybatch", "LegacyBatch Inc", "5734", 100)
    )
    with pytest.raises(InvalidCardStateError, match="settled"):
        await issuer.refund_transaction(pending.id, "refund:pending")

    settled = await issuer.complete_transaction(pending.id)
    with pytest.raises(InvalidCardStateError, match="authorized"):
        await issuer.reverse_transaction(settled.id, "reverse:settled")
