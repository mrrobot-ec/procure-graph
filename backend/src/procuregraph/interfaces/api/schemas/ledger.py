"""Paged ledger and demo-verification response schemas."""

from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class LedgerEventResponse(BaseModel):
    """One public hash-chained ledger event."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    mission_id: UUID
    seq: Annotated[int, Field(ge=1)]
    event_type: str
    schema_version: Annotated[int, Field(ge=1)]
    occurred_at: AwareDatetime
    payload: dict[str, object]
    event_hash: str
    previous_hash: str | None
    causation_id: str | None
    task_id: UUID | None
    payment_id: UUID | None
    trace_id: str | None


class LedgerEventPageResponse(BaseModel):
    """A sequence page and its next exclusive cursor."""

    model_config = ConfigDict(extra="forbid")

    events: tuple[LedgerEventResponse, ...]
    next_seq: Annotated[int, Field(ge=1)] | None


class ReconciliationResponse(BaseModel):
    """Attempt reconciliation counts."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    confirmed_attempts: Annotated[int, Field(ge=0)]
    unresolved_attempts: Annotated[int, Field(ge=0)]
    mismatched_attempts: Annotated[int, Field(ge=0)]


class JournalResponse(BaseModel):
    """Journal-derived mission totals in integer minor units."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    allocated_minor: int
    reserved_minor: int
    committed_minor: int
    released_minor: int


class LedgerSummaryResponse(BaseModel):
    """The reconciliation/journal proof consumed by demo-verify."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    mission_id: UUID
    chain_valid: bool
    reconciliation: ReconciliationResponse
    journal: JournalResponse
