"""Agent status machine: full legal + illegal matrix and the sequence property."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from procuregraph.domain.agents.errors import InvalidAgentTransitionError
from procuregraph.domain.agents.status import (
    AGENT_TRANSITIONS,
    AgentStatus,
    require_agent_transition,
)

LEGAL = [
    (AgentStatus.DRAFT, AgentStatus.EVALUATING),
    (AgentStatus.DRAFT, AgentStatus.ACTIVE),
    (AgentStatus.EVALUATING, AgentStatus.DRAFT),
    (AgentStatus.EVALUATING, AgentStatus.ACTIVE),
    (AgentStatus.ACTIVE, AgentStatus.FROZEN),
    (AgentStatus.ACTIVE, AgentStatus.EVALUATING),
    (AgentStatus.FROZEN, AgentStatus.ACTIVE),
]

ILLEGAL = [
    (current, target)
    for current in AgentStatus
    for target in AgentStatus
    if (current, target) not in LEGAL
]


def test_statuses_are_lowercase_strings_mirroring_the_db_check() -> None:
    assert [s.value for s in AgentStatus] == ["draft", "evaluating", "active", "frozen"]


def test_the_table_is_exactly_the_legal_set() -> None:
    table = {
        (current, target) for current, targets in AGENT_TRANSITIONS.items() for target in targets
    }
    assert table == set(LEGAL)


@pytest.mark.parametrize(("current", "target"), LEGAL)
def test_legal_transitions_return_the_target(current: AgentStatus, target: AgentStatus) -> None:
    assert require_agent_transition(current, target) is target


@pytest.mark.parametrize(("current", "target"), ILLEGAL)
def test_illegal_transitions_raise(current: AgentStatus, target: AgentStatus) -> None:
    with pytest.raises(InvalidAgentTransitionError):
        require_agent_transition(current, target)


@given(targets=st.lists(st.sampled_from(list(AgentStatus)), max_size=12))
def test_no_sequence_of_attempts_reaches_an_illegal_state(
    targets: list[AgentStatus],
) -> None:
    state = AgentStatus.DRAFT
    for target in targets:
        previous = state
        try:
            state = require_agent_transition(previous, target)
        except InvalidAgentTransitionError:
            assert state is previous
            continue
        assert state is target
        assert target in AGENT_TRANSITIONS[previous]
