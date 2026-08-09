"""PaymentAttempt status machine including the settlement_unknown hold."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from procuregraph.domain.payment.attempt import (
    ATTEMPT_TRANSITIONS,
    AttemptStatus,
    PaymentAttempt,
)
from procuregraph.domain.payment.errors import InvalidTransitionError
from tests.unit.domain.payment.conftest import ATTEMPT, MISSION, PROPOSAL_ID

LEGAL = [
    (AttemptStatus.PENDING, AttemptStatus.SUBMITTED),
    (AttemptStatus.SUBMITTED, AttemptStatus.RECONCILING),
    (AttemptStatus.SUBMITTED, AttemptStatus.CONFIRMED),
    (AttemptStatus.SUBMITTED, AttemptStatus.FAILED),
    (AttemptStatus.RECONCILING, AttemptStatus.SETTLEMENT_UNKNOWN),
    (AttemptStatus.RECONCILING, AttemptStatus.CONFIRMED),
    (AttemptStatus.RECONCILING, AttemptStatus.FAILED),
    (AttemptStatus.SETTLEMENT_UNKNOWN, AttemptStatus.CONFIRMED),
    (AttemptStatus.SETTLEMENT_UNKNOWN, AttemptStatus.FAILED),
]

ILLEGAL = [
    (current, target)
    for current in AttemptStatus
    for target in AttemptStatus
    if (current, target) not in LEGAL and target is not AttemptStatus.PENDING
]


def make_attempt() -> PaymentAttempt:
    return PaymentAttempt(
        id=ATTEMPT, proposal_id=PROPOSAL_ID, mission_id=MISSION, idempotency_key="att-1"
    )


def test_statuses_are_lowercase_strings_mirroring_the_db_check() -> None:
    assert [s.value for s in AttemptStatus] == [
        "pending",
        "submitted",
        "reconciling",
        "settlement_unknown",
        "confirmed",
        "failed",
    ]


def test_the_table_is_exactly_the_legal_set() -> None:
    table = {
        (current, target) for current, targets in ATTEMPT_TRANSITIONS.items() for target in targets
    }
    assert table == set(LEGAL)


def test_confirmed_never_regresses() -> None:
    assert ATTEMPT_TRANSITIONS[AttemptStatus.CONFIRMED] == frozenset()


def test_no_intent_moves_into_pending() -> None:
    assert all(AttemptStatus.PENDING not in targets for targets in ATTEMPT_TRANSITIONS.values())


@pytest.mark.parametrize(("current", "target"), ILLEGAL)
def test_illegal_transitions_raise_and_leave_status_unchanged(
    current: AttemptStatus, target: AttemptStatus
) -> None:
    attempt = make_attempt()
    attempt.status = current
    move = {
        AttemptStatus.SUBMITTED: attempt.submit,
        AttemptStatus.RECONCILING: attempt.begin_reconciliation,
        AttemptStatus.SETTLEMENT_UNKNOWN: attempt.hold_as_settlement_unknown,
        AttemptStatus.CONFIRMED: lambda: attempt.confirm("0xabc"),
        AttemptStatus.FAILED: attempt.fail,
    }[target]
    with pytest.raises(InvalidTransitionError):
        move()
    assert attempt.status is current


def test_the_happy_settlement_path_records_the_rail_ref() -> None:
    attempt = make_attempt()
    attempt.submit()
    attempt.begin_reconciliation()
    attempt.confirm("0xdeadbeef")
    assert attempt.status is AttemptStatus.CONFIRMED
    assert attempt.rail_ref == "0xdeadbeef"


def test_the_unknown_hold_resolves_to_confirmed_exactly_once() -> None:
    attempt = make_attempt()
    attempt.submit()
    attempt.begin_reconciliation()
    attempt.hold_as_settlement_unknown()
    attempt.confirm("0xabc")
    with pytest.raises(InvalidTransitionError):
        attempt.hold_as_settlement_unknown()


def test_liveness_mirrors_the_partial_unique_guard() -> None:
    attempt = make_attempt()
    assert attempt.is_live
    attempt.submit()
    attempt.fail()
    assert not attempt.is_live


def test_attempts_compare_by_id() -> None:
    assert make_attempt() == make_attempt()
    assert make_attempt() != "not-an-attempt"
    assert hash(make_attempt()) == hash(make_attempt())


@given(targets=st.lists(st.sampled_from(list(AttemptStatus)), max_size=12))
def test_no_sequence_of_attempts_reaches_an_illegal_state(
    targets: list[AttemptStatus],
) -> None:
    attempt = make_attempt()
    moves = {
        AttemptStatus.SUBMITTED: attempt.submit,
        AttemptStatus.RECONCILING: attempt.begin_reconciliation,
        AttemptStatus.SETTLEMENT_UNKNOWN: attempt.hold_as_settlement_unknown,
        AttemptStatus.CONFIRMED: lambda: attempt.confirm("0xabc"),
        AttemptStatus.FAILED: attempt.fail,
    }
    for target in targets:
        if target is AttemptStatus.PENDING:
            continue
        previous = attempt.status
        try:
            moves[target]()
        except InvalidTransitionError:
            assert attempt.status is previous
            continue
        assert attempt.status is target
        assert target in ATTEMPT_TRANSITIONS[previous]
