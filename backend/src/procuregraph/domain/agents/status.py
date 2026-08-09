"""AgentStatus vocabulary and its allowed-transitions table (ADR-003 rev 2)."""

from __future__ import annotations

from enum import StrEnum
from types import MappingProxyType
from typing import Final

from procuregraph.domain.agents.errors import InvalidAgentTransitionError


class AgentStatus(StrEnum):
    DRAFT = "draft"
    EVALUATING = "evaluating"
    ACTIVE = "active"
    FROZEN = "frozen"


AGENT_TRANSITIONS: Final = MappingProxyType(
    {
        AgentStatus.DRAFT: frozenset({AgentStatus.EVALUATING, AgentStatus.ACTIVE}),
        AgentStatus.EVALUATING: frozenset({AgentStatus.DRAFT, AgentStatus.ACTIVE}),
        AgentStatus.ACTIVE: frozenset({AgentStatus.FROZEN, AgentStatus.EVALUATING}),
        AgentStatus.FROZEN: frozenset({AgentStatus.ACTIVE}),
    }
)


def require_agent_transition(current: AgentStatus, target: AgentStatus) -> AgentStatus:
    """Return the target status, raising when the move is not in the table."""
    if target not in AGENT_TRANSITIONS[current]:
        raise InvalidAgentTransitionError(current.value, target.value)
    return target
