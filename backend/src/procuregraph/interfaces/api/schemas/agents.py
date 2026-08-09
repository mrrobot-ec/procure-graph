"""Agent registry request and response schemas."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from procuregraph.application.ports.agent_queries import EvaluationStatus
from procuregraph.domain.agents.status import AgentStatus


class AgentCreateRequest(BaseModel):
    """A user-authored agent definition with no spend authority."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=120)]
    description: Annotated[str, Field(min_length=1, max_length=4_000)]
    rules: tuple[str, ...] = ()


class AgentUpdateRequest(BaseModel):
    """A non-empty partial edit to mutable agent-definition fields."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=120)] | None = None
    description: Annotated[str, Field(min_length=1, max_length=4_000)] | None = None
    rules: tuple[str, ...] | None = None

    @model_validator(mode="after")
    def require_change(self) -> AgentUpdateRequest:
        if self.name is None and self.description is None and self.rules is None:
            raise ValueError("agent update requires at least one field")
        return self


class AgentResponse(BaseModel):
    """A stable agent-definition projection."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: UUID
    name: str
    description: str
    rules: tuple[str, ...]
    status: AgentStatus
    active_prompt_version_id: UUID | None


class AgentListResponse(BaseModel):
    """The agent registry collection."""

    model_config = ConfigDict(extra="forbid")

    agents: tuple[AgentResponse, ...]


class AgentCreatedResponse(BaseModel):
    """The create-agent use case result."""

    model_config = ConfigDict(extra="forbid")

    agent_id: UUID
    replayed: bool


class AgentGenerateRequest(BaseModel):
    """Optional generation overrides; omitted values use the stored definition."""

    model_config = ConfigDict(extra="forbid")

    description: Annotated[str, Field(min_length=1, max_length=4_000)] | None = None
    rules: tuple[str, ...] | None = None


class PromptGenerationResponse(BaseModel):
    """The asynchronously generated candidate prompt version."""

    model_config = ConfigDict(extra="forbid")

    prompt_version_id: UUID
    version: Annotated[int, Field(ge=1)]
    boilerplate_hash: str


class AgentActivateRequest(BaseModel):
    """The gated prompt version selected for activation."""

    model_config = ConfigDict(extra="forbid")

    prompt_version_id: UUID


class AgentActivationResponse(BaseModel):
    """The deterministic activation-gate result."""

    model_config = ConfigDict(extra="forbid")

    activated: bool
    failed_gates: tuple[str, ...]
    replayed: bool


class AgentFreezeRequest(BaseModel):
    """Mission-scoped authority quarantine input."""

    model_config = ConfigDict(extra="forbid")

    mission_id: UUID
    reason: Annotated[str, Field(min_length=1)]


class AgentFreezeResponse(BaseModel):
    """The freeze and mission-grant revocation result."""

    model_config = ConfigDict(extra="forbid")

    frozen: bool
    grant_revoked: bool
    replayed: bool


class EvaluationProgressResponse(BaseModel):
    """Observable progress for a bounded agent evaluation."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    agent_id: UUID
    status: EvaluationStatus
    completed_cases: Annotated[int, Field(ge=0)]
    total_cases: Annotated[int, Field(ge=0)]
    prompt_version_id: UUID | None
