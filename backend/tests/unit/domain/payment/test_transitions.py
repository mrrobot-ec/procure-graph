"""The full proposal transition matrix: every legal and illegal pair, plus the
Hypothesis state-machine property (no sequence reaches an illegal state)."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from procuregraph.domain.payment.errors import InvalidTransitionError
from procuregraph.domain.payment.states import ProposalState
from procuregraph.domain.payment.transitions import PROPOSAL_TRANSITIONS, transition

LEGAL = [
    (ProposalState.PROPOSED, ProposalState.POLICY_ALLOWED),
    (ProposalState.PROPOSED, ProposalState.POLICY_BLOCKED),
    (ProposalState.PROPOSED, ProposalState.POLICY_ESCALATED),
    (ProposalState.POLICY_ALLOWED, ProposalState.RESERVED),
    (ProposalState.POLICY_ESCALATED, ProposalState.POLICY_ALLOWED),
    (ProposalState.POLICY_ESCALATED, ProposalState.POLICY_BLOCKED),
    (ProposalState.RESERVED, ProposalState.EXECUTING),
    (ProposalState.EXECUTING, ProposalState.SETTLED),
    (ProposalState.EXECUTING, ProposalState.FAILED),
    (ProposalState.FAILED, ProposalState.COMPENSATED),
]

ILLEGAL = [
    (current, target)
    for current in ProposalState
    for target in ProposalState
    if (current, target) not in LEGAL
]


def test_the_table_is_exactly_the_design_01_section_5_machine() -> None:
    table = {
        (current, target) for current, targets in PROPOSAL_TRANSITIONS.items() for target in targets
    }
    assert table == set(LEGAL)


@pytest.mark.parametrize(("current", "target"), LEGAL)
def test_legal_transitions_return_the_target(current: ProposalState, target: ProposalState) -> None:
    assert transition(current, target) is target


@pytest.mark.parametrize(("current", "target"), ILLEGAL)
def test_illegal_transitions_raise(current: ProposalState, target: ProposalState) -> None:
    with pytest.raises(InvalidTransitionError) as exc:
        transition(current, target)
    assert exc.value.entity == "payment_proposal"
    assert exc.value.current == current.value
    assert exc.value.target == target.value


def test_settled_is_terminal_new_spend_means_a_new_proposal() -> None:
    assert PROPOSAL_TRANSITIONS[ProposalState.SETTLED] == frozenset()


def test_blocked_and_compensated_are_terminal() -> None:
    assert PROPOSAL_TRANSITIONS[ProposalState.POLICY_BLOCKED] == frozenset()
    assert PROPOSAL_TRANSITIONS[ProposalState.COMPENSATED] == frozenset()


@given(targets=st.lists(st.sampled_from(list(ProposalState)), max_size=14))
def test_no_sequence_of_attempts_reaches_an_illegal_state(
    targets: list[ProposalState],
) -> None:
    state = ProposalState.PROPOSED
    for target in targets:
        previous = state
        try:
            state = transition(previous, target)
        except InvalidTransitionError:
            assert state is previous
            continue
        assert state is target
        assert target in PROPOSAL_TRANSITIONS[previous]
