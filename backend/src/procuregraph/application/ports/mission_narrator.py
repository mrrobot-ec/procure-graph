"""Read-only narration port over committed mission-ledger facts."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class LedgerNarrationFact:
    """One committed ledger row prepared for the narration role."""

    event_id: UUID
    event_seq: int
    occurred_at: datetime
    event_type: str
    payload: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class NarratedLedgerEntry:
    """Human-readable text mapped back to one committed ledger sequence."""

    event_id: UUID
    event_seq: int
    occurred_at: datetime
    headline: str
    detail: str


@dataclass(frozen=True, slots=True)
class MissionNarration:
    """Schema-locked narration plus exact prompt provenance."""

    entries: tuple[NarratedLedgerEntry, ...]
    mission_summary: str
    flags: tuple[str, ...]
    prompt_version: str
    system_fingerprint: str | None


class MissionNarratorPort(Protocol):
    """Turn ordered committed facts into UI narration, without changing facts."""

    async def narrate(
        self,
        mission_status: Literal["completed", "failed"],
        events: Sequence[LedgerNarrationFact],
    ) -> MissionNarration:
        """Return exactly one validated narrative entry per input event."""
        ...
