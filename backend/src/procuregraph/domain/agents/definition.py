"""AgentDefinition aggregate root: a user-created agent that holds NO spend authority.

Spend capability lives exclusively in SpendGrant records (grant.py); nothing on
this aggregate can move money (ADR-003 rev 2).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from procuregraph.domain.agents.errors import ActivationBlockedError
from procuregraph.domain.agents.prompt_version import PromptVersion
from procuregraph.domain.agents.status import AgentStatus, require_agent_transition
from procuregraph.domain.shared.ids import AgentId, PromptVersionId


@dataclass(eq=False)
class AgentDefinition:
    """Aggregate root over an agent's identity, rules, and prompt lifecycle.

    Invariant: activation requires a gated PromptVersion of this agent; status
    only moves along AGENT_TRANSITIONS; no spend authority lives here.
    """

    id: AgentId
    name: str
    description: str
    rules: tuple[str, ...] = ()
    status: AgentStatus = field(default=AgentStatus.DRAFT)
    active_prompt_version_id: PromptVersionId | None = None

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, AgentDefinition):
            return NotImplemented
        return self.id == other.id

    def __hash__(self) -> int:
        return hash(self.id)

    def begin_evaluation(self) -> None:
        self.status = require_agent_transition(self.status, AgentStatus.EVALUATING)

    def end_evaluation(self) -> None:
        """Return to draft when the eval job finishes, fails, or times out."""
        self.status = require_agent_transition(self.status, AgentStatus.DRAFT)

    def activate(self, prompt: PromptVersion) -> None:
        """Activate on a gated prompt version belonging to this agent."""
        if prompt.agent_id != self.id:
            raise ActivationBlockedError("prompt version belongs to another agent")
        if not prompt.is_gated:
            raise ActivationBlockedError("activation requires a gated prompt version")
        self.status = require_agent_transition(self.status, AgentStatus.ACTIVE)
        self.active_prompt_version_id = prompt.id

    def freeze(self) -> None:
        self.status = require_agent_transition(self.status, AgentStatus.FROZEN)

    def reactivate(self) -> None:
        """A human lifts a freeze; the previously gated version must still exist."""
        if self.active_prompt_version_id is None:
            raise ActivationBlockedError("reactivation requires a gated prompt version")
        self.status = require_agent_transition(self.status, AgentStatus.ACTIVE)
