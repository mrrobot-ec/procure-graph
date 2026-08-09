"""PromptQueriesPort: prompt-version and evaluation-report read models."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from procuregraph.domain.shared.ids import AgentId, PromptVersionId


@dataclass(frozen=True, slots=True)
class PromptVersionReadModel:
    """One immutable prompt version and its gating timestamp."""

    id: PromptVersionId
    agent_id: AgentId
    version: int
    content_hash: str
    boilerplate_hash: str
    gated_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class EvalReportReadModel:
    """The stable evaluation report returned by the prompt registry API."""

    prompt_version_id: PromptVersionId
    metrics: Mapping[str, float]
    determinism_runs: int
    determinism_passes: int
    raw: Mapping[str, str]


class PromptQueriesPort(Protocol):
    """Reads prompt versions and reports without widening aggregate repositories."""

    async def list_versions(self, agent_id: AgentId) -> tuple[PromptVersionReadModel, ...]:
        """Return every immutable prompt version for an agent."""
        ...

    async def eval_report(self, prompt_version_id: PromptVersionId) -> EvalReportReadModel | None:
        """Return the persisted evaluation report, if available."""
        ...
