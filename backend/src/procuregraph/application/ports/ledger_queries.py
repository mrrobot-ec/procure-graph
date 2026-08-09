"""LedgerQueriesPort: paged evidence and demo-verification read models."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from procuregraph.domain.shared.ids import MissionId, PaymentId, TaskId


@dataclass(frozen=True, slots=True)
class LedgerEventReadModel:
    """One public ledger event with byte fields represented as lowercase hex."""

    mission_id: MissionId
    seq: int
    event_type: str
    schema_version: int
    occurred_at: datetime
    payload: Mapping[str, object]
    event_hash: str
    previous_hash: str | None
    causation_id: str | None = None
    task_id: TaskId | None = None
    payment_id: PaymentId | None = None
    trace_id: str | None = None


@dataclass(frozen=True, slots=True)
class LedgerEventPage:
    """A strictly increasing page and the next sequence cursor, if any."""

    events: tuple[LedgerEventReadModel, ...]
    next_seq: int | None


@dataclass(frozen=True, slots=True)
class ReconciliationReadModel:
    """Payment-attempt reconciliation counts for demo verification."""

    confirmed_attempts: int
    unresolved_attempts: int
    mismatched_attempts: int


@dataclass(frozen=True, slots=True)
class JournalReadModel:
    """Journal-derived mission totals in integer minor units."""

    allocated_minor: int
    reserved_minor: int
    committed_minor: int
    released_minor: int


@dataclass(frozen=True, slots=True)
class LedgerSummaryReadModel:
    """The reconciliation and journal proof used by demo-verify."""

    mission_id: MissionId
    chain_valid: bool
    reconciliation: ReconciliationReadModel
    journal: JournalReadModel


class LedgerQueriesPort(Protocol):
    """Reads paged evidence and derived verification summaries."""

    async def events(self, mission_id: MissionId, after_seq: int, limit: int) -> LedgerEventPage:
        """Return events after the exclusive sequence cursor."""
        ...

    async def summary(self, mission_id: MissionId) -> LedgerSummaryReadModel | None:
        """Return the mission's reconciliation/journal proof when it exists."""
        ...
