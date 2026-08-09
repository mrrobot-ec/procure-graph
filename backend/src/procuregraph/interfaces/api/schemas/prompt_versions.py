"""Prompt-version and evaluation-report response schemas."""

from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class PromptVersionResponse(BaseModel):
    """One immutable prompt version."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: UUID
    agent_id: UUID
    version: Annotated[int, Field(ge=1)]
    content_hash: str
    boilerplate_hash: str
    gated_at: AwareDatetime | None


class PromptVersionListResponse(BaseModel):
    """Every prompt version of one agent."""

    model_config = ConfigDict(extra="forbid")

    prompt_versions: tuple[PromptVersionResponse, ...]


class EvalReportResponse(BaseModel):
    """A prompt version's persisted evaluation report."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    prompt_version_id: UUID
    metrics: dict[str, float]
    determinism_runs: Annotated[int, Field(ge=0)]
    determinism_passes: Annotated[int, Field(ge=0)]
    raw: dict[str, str]
