"""AgentQueriesPort: API-facing agent and evaluation-progress read models."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from procuregraph.domain.agents.status import AgentStatus
from procuregraph.domain.shared.ids import AgentId, PromptVersionId


class EvaluationStatus(StrEnum):
    """Lowercase evaluation job states exposed by the registry."""

    PENDING = "pending"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class AgentReadModel:
    """The stable agent-definition projection exposed through the REST boundary."""

    id: AgentId
    name: str
    description: str
    rules: tuple[str, ...]
    status: AgentStatus
    active_prompt_version_id: PromptVersionId | None = None


@dataclass(frozen=True, slots=True)
class EvaluationProgressReadModel:
    """A bounded prompt-evaluation job's observable progress."""

    agent_id: AgentId
    status: EvaluationStatus
    completed_cases: int
    total_cases: int
    prompt_version_id: PromptVersionId | None = None


class AgentQueriesPort(Protocol):
    """Reads registry projections without exposing aggregate repositories."""

    async def list_agents(self) -> tuple[AgentReadModel, ...]:
        """Return every agent projection in stable storage order."""
        ...

    async def get(self, agent_id: AgentId) -> AgentReadModel | None:
        """Return one agent projection, or None when absent."""
        ...

    async def evaluation_progress(self, agent_id: AgentId) -> EvaluationProgressReadModel | None:
        """Return the latest evaluation progress for an agent."""
        ...
