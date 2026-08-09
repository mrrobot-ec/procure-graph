"""Agent registry: definitions, immutable prompt versions, spend grants."""

from procuregraph.domain.agents.definition import AgentDefinition
from procuregraph.domain.agents.errors import (
    ActivationBlockedError,
    AgentsError,
    AlreadyGatedError,
    AlreadyRevokedError,
    InvalidAgentTransitionError,
    InvalidGrantError,
    InvalidPromptVersionError,
)
from procuregraph.domain.agents.events import (
    AgentActivated,
    AgentCreated,
    AgentFrozen,
    PromptVersionGated,
    SpendGrantRevoked,
)
from procuregraph.domain.agents.grant import SpendGrant, effective_grant
from procuregraph.domain.agents.prompt_version import PromptVersion
from procuregraph.domain.agents.status import (
    AGENT_TRANSITIONS,
    AgentStatus,
    require_agent_transition,
)

__all__ = [
    "AGENT_TRANSITIONS",
    "ActivationBlockedError",
    "AgentActivated",
    "AgentCreated",
    "AgentDefinition",
    "AgentFrozen",
    "AgentStatus",
    "AgentsError",
    "AlreadyGatedError",
    "AlreadyRevokedError",
    "InvalidAgentTransitionError",
    "InvalidGrantError",
    "InvalidPromptVersionError",
    "PromptVersion",
    "PromptVersionGated",
    "SpendGrant",
    "SpendGrantRevoked",
    "effective_grant",
    "require_agent_transition",
]
