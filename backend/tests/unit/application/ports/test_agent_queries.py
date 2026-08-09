"""Agent query read-model vocabulary."""

from uuid import UUID

from procuregraph.application.ports.agent_queries import (
    AgentReadModel,
    EvaluationProgressReadModel,
    EvaluationStatus,
)
from procuregraph.domain.agents.status import AgentStatus
from procuregraph.domain.shared.ids import AgentId


def test_agent_and_progress_read_models_use_lowercase_statuses() -> None:
    agent_id = AgentId(UUID(int=1))
    agent = AgentReadModel(agent_id, "agent", "description", (), AgentStatus.DRAFT)
    progress = EvaluationProgressReadModel(agent_id, EvaluationStatus.RUNNING, 1, 5)
    assert agent.status.value == "draft"
    assert progress.status.value == "running"
