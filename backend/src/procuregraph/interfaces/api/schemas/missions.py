"""Mission request and response schemas."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from procuregraph.domain.mandate.status import MandateStatus


class MissionCreateRequest(BaseModel):
    """A natural-language outcome mandate to compile."""

    model_config = ConfigDict(extra="forbid")

    nl_request: Annotated[str, Field(min_length=1, max_length=10_000)]


class MissionResponse(BaseModel):
    """A stable mission projection with money and quality in integer units."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: UUID
    objective: str
    status: MandateStatus
    total_budget_minor: Annotated[int, Field(ge=0)]
    minimum_quality_bp: Annotated[int, Field(ge=0, le=10_000)]
    attack_simulation_enabled: bool


class ApprovalRequest(BaseModel):
    """The complete approval proof; a bare approved boolean is invalid."""

    model_config = ConfigDict(extra="forbid")

    proposal_id: UUID
    proposal_version: Annotated[int, Field(ge=1)]
    merchant_amount_digest: Annotated[str, Field(min_length=1)]
    approver: Annotated[str, Field(min_length=1)]
    decided_at: AwareDatetime


class RejectionRequest(BaseModel):
    """The complete rejection proof for one immutable proposal version."""

    model_config = ConfigDict(extra="forbid")

    proposal_id: UUID
    proposal_version: Annotated[int, Field(ge=1)]
    merchant_amount_digest: Annotated[str, Field(min_length=1)]
    approver: Annotated[str, Field(min_length=1)]
    decided_at: AwareDatetime


class MissionDecisionResponse(BaseModel):
    """Acknowledgement of a first-writer terminal escalation decision."""

    model_config = ConfigDict(extra="forbid")

    mission_id: UUID
    proposal_id: UUID
    decision: Literal["approved", "rejected"]


class AttackSimulationRequest(BaseModel):
    """The labeled demo-only compromise switch."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool


class AttackSimulationResponse(BaseModel):
    """The accepted pre-run simulation setting."""

    model_config = ConfigDict(extra="forbid")

    mission_id: UUID
    enabled: bool
