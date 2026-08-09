"""Agents errors form a typed hierarchy under DomainError."""

import pytest

from procuregraph.domain.agents.errors import (
    ActivationBlockedError,
    AgentsError,
    AlreadyGatedError,
    AlreadyRevokedError,
    InvalidAgentTransitionError,
    InvalidGrantError,
    InvalidPromptVersionError,
)
from procuregraph.domain.shared.errors import DomainError


@pytest.mark.parametrize(
    "error",
    [
        InvalidAgentTransitionError("draft", "frozen"),
        ActivationBlockedError("bad"),
        AlreadyGatedError("bad"),
        InvalidPromptVersionError("bad"),
        InvalidGrantError("bad"),
        AlreadyRevokedError("bad"),
    ],
)
def test_every_agents_error_is_a_domain_error(error: AgentsError) -> None:
    assert isinstance(error, AgentsError)
    assert isinstance(error, DomainError)


def test_transition_errors_carry_machine_readable_context() -> None:
    error = InvalidAgentTransitionError("draft", "frozen")
    assert (error.current, error.target) == ("draft", "frozen")
