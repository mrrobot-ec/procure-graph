"""Authorization checks run in the normative first-hit order."""

from dataclasses import replace
from datetime import timedelta

import pytest

from procuregraph.domain.payment.credential import CredentialState
from procuregraph.infrastructure.rails.rain.decision import (
    AuthorizationFacts,
    AuthorizationRequest,
    DeclineReason,
    decide_authorization,
)
from procuregraph.infrastructure.rails.rain.store import (
    AuthorizationState,
    CardLimit,
    CardRecord,
    LimitMode,
    MerchantScope,
    TransactionRecord,
)

from .conftest import NOW


def card() -> CardRecord:
    return CardRecord(
        id="card-1",
        user_id="user-1",
        state=CredentialState.ACTIVE,
        limit=CardLimit(1_200, LimitMode.PER_AUTHORIZATION),
        scope=MerchantScope(
            merchant_id="merchant-ok",
            merchant_name="Allowed Merchant",
            allowed_mccs=("5734",),
            single_use=True,
            expires_at=NOW + timedelta(minutes=20),
        ),
        display_name="purchase",
        last4="4242",
        expiration_month="08",
        expiration_year="2026",
    )


def request() -> AuthorizationRequest:
    return AuthorizationRequest("card-1", "merchant-ok", "Allowed Merchant", "5734", 1_200)


def prior(state: AuthorizationState = AuthorizationState.AUTHORIZED) -> TransactionRecord:
    return TransactionRecord(
        id="tx-prior",
        card_id="card-1",
        amount_cents=100,
        currency="USD",
        merchant_name="Allowed Merchant",
        merchant_category_code="5734",
        merchant_id="merchant-ok",
        state=state,
        declined_reason=None,
        authorized_at=NOW,
        posted_at=None,
    )


@pytest.mark.parametrize(
    ("mutate_card", "authorization", "transactions", "expected"),
    [
        (
            lambda value: replace(value, state=CredentialState.LOCKED),
            replace(request(), merchant_id="wrong", mcc="0000", amount_cents=9_700),
            (prior(),),
            DeclineReason.CARD_INACTIVE,
        ),
        (
            lambda value: replace(
                value, scope=replace(value.scope, expires_at=NOW - timedelta(seconds=1))
            ),
            replace(request(), merchant_id="wrong", mcc="0000", amount_cents=9_700),
            (prior(),),
            DeclineReason.CARD_EXPIRED,
        ),
        (
            lambda value: value,
            replace(request(), merchant_id="wrong", mcc="0000", amount_cents=9_700),
            (prior(),),
            DeclineReason.SINGLE_USE_EXHAUSTED,
        ),
        (
            lambda value: value,
            replace(request(), merchant_id="wrong", mcc="0000", amount_cents=9_700),
            (),
            DeclineReason.MERCHANT_NOT_ALLOWED,
        ),
        (
            lambda value: value,
            replace(request(), mcc="0000", amount_cents=9_700),
            (),
            DeclineReason.MCC_NOT_ALLOWED,
        ),
        (
            lambda value: value,
            replace(request(), amount_cents=9_700),
            (),
            DeclineReason.OVER_LIMIT,
        ),
    ],
)
def test_first_hit_decline_table(mutate_card, authorization, transactions, expected) -> None:
    facts = AuthorizationFacts(mutate_card(card()), authorization, transactions, NOW)
    assert decide_authorization(facts) is expected


def test_valid_authorization_has_no_decline_reason() -> None:
    assert decide_authorization(AuthorizationFacts(card(), request(), (), NOW)) is None


def test_all_time_limit_uses_prior_authorized_and_settled_amounts() -> None:
    all_time = replace(
        card(),
        limit=CardLimit(1_200, LimitMode.ALL_TIME),
        scope=replace(card().scope, single_use=False),
    )
    settled = replace(prior(AuthorizationState.SETTLED), amount_cents=800)
    attempted = replace(request(), amount_cents=401)

    assert decide_authorization(AuthorizationFacts(all_time, attempted, (settled,), NOW)) is (
        DeclineReason.OVER_LIMIT
    )


def test_declined_transactions_do_not_consume_all_time_limit() -> None:
    all_time = replace(
        card(),
        limit=CardLimit(1_200, LimitMode.ALL_TIME),
        scope=replace(card().scope, single_use=False),
    )
    declined = replace(
        prior(AuthorizationState.REJECTED),
        amount_cents=9_700,
        declined_reason=DeclineReason.MERCHANT_NOT_ALLOWED,
    )

    assert decide_authorization(AuthorizationFacts(all_time, request(), (declined,), NOW)) is None
