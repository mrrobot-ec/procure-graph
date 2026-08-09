"""Mandate status machine: full legal + illegal transition matrix.

Includes the Hypothesis state-machine property required by design/07 §5:
no generated sequence of transition attempts reaches an illegal state.
"""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from procuregraph.domain.mandate.errors import InvalidMandateTransitionError
from procuregraph.domain.mandate.status import (
    MANDATE_TRANSITIONS,
    MandateStatus,
    require_mandate_transition,
)

LEGAL = [
    (MandateStatus.DRAFT, MandateStatus.ACTIVE),
    (MandateStatus.DRAFT, MandateStatus.FAILED),
    (MandateStatus.ACTIVE, MandateStatus.COMPLETED),
    (MandateStatus.ACTIVE, MandateStatus.FROZEN),
    (MandateStatus.ACTIVE, MandateStatus.FAILED),
    (MandateStatus.FROZEN, MandateStatus.ACTIVE),
    (MandateStatus.FROZEN, MandateStatus.FAILED),
]

ILLEGAL = [
    (current, target)
    for current in MandateStatus
    for target in MandateStatus
    if (current, target) not in LEGAL
]


def test_states_are_lowercase_strings_mirroring_the_db_check() -> None:
    assert [s.value for s in MandateStatus] == [
        "draft",
        "active",
        "completed",
        "frozen",
        "failed",
    ]


def test_the_table_is_exactly_the_legal_set() -> None:
    table = {
        (current, target) for current, targets in MANDATE_TRANSITIONS.items() for target in targets
    }
    assert table == set(LEGAL)


@pytest.mark.parametrize(("current", "target"), LEGAL)
def test_legal_transitions_return_the_target(current: MandateStatus, target: MandateStatus) -> None:
    assert require_mandate_transition(current, target) is target


@pytest.mark.parametrize(("current", "target"), ILLEGAL)
def test_illegal_transitions_raise(current: MandateStatus, target: MandateStatus) -> None:
    with pytest.raises(InvalidMandateTransitionError) as exc:
        require_mandate_transition(current, target)
    assert exc.value.current == current.value
    assert exc.value.target == target.value


@given(targets=st.lists(st.sampled_from(list(MandateStatus)), max_size=12))
def test_no_sequence_of_attempts_reaches_an_illegal_state(
    targets: list[MandateStatus],
) -> None:
    state = MandateStatus.DRAFT
    for target in targets:
        previous = state
        try:
            state = require_mandate_transition(previous, target)
        except InvalidMandateTransitionError:
            assert state is previous
            continue
        assert state is target
        assert target in MANDATE_TRANSITIONS[previous]
