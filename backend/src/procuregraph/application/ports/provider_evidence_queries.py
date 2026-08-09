"""Candidate cross-mission evidence rows exposed to the application reuse policy."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.shared.ids import MissionId, ProviderId, TaskId
from procuregraph.domain.shared.money import Money
from procuregraph.domain.shared.quality import BasisPoints


@dataclass(frozen=True, slots=True)
class ProviderEvidenceProfile:
    """Exact task/provider facts that prior evidence must match."""

    objective: str
    quantity: int
    deadline_seconds: int
    provider_ids: tuple[ProviderId, ...]


@dataclass(frozen=True, slots=True)
class AuditionEventProof:
    """Candidate append-only event that may prove one audition row."""

    seq: int
    occurred_at: datetime
    payload: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class VerificationEventProof:
    """Candidate terminal verification event for a source mission."""

    seq: int
    occurred_at: datetime


@dataclass(frozen=True, slots=True)
class ProviderEvidenceCandidate:
    """One persisted audition and the event candidate joined to it by the adapter."""

    audition_id: UUID
    source_task_id: TaskId
    provider_id: ProviderId
    evidence_class: EvidenceClass
    quality: BasisPoints
    latency_ms: int
    cost: Money
    observed_at: datetime
    event_proof: AuditionEventProof | None


@dataclass(frozen=True, slots=True)
class ProviderEvidenceCandidateSet:
    """Untrusted read-model candidates; the injected policy decides eligibility."""

    source_mission_id: MissionId
    source_status: str
    profile: ProviderEvidenceProfile
    source_provider_ids: tuple[ProviderId, ...]
    verifications: tuple[VerificationEventProof, ...]
    auditions: tuple[ProviderEvidenceCandidate, ...]


@dataclass(frozen=True, slots=True)
class ReusableAuditionEvidence:
    """A prior audition accepted by the authoritative application policy."""

    audition_id: UUID
    source_mission_id: MissionId
    source_task_id: TaskId
    provider_id: ProviderId
    evidence_class: EvidenceClass
    quality: BasisPoints
    latency_ms: int
    cost: Money
    observed_at: datetime
    source_event_seq: int


@dataclass(frozen=True, slots=True)
class ReusableEvidenceSet:
    """One prior verified mission covering the target provider set exactly."""

    source_mission_id: MissionId
    verification_event_seq: int
    auditions: tuple[ReusableAuditionEvidence, ...]


@dataclass(frozen=True, slots=True)
class ReusableEvidenceQuery:
    """Point-in-time candidate query, optionally pinned to exact source rows."""

    target_mission_id: MissionId
    profile: ProviderEvidenceProfile
    as_of: datetime
    source_mission_id: MissionId | None = None
    audition_ids: tuple[UUID, ...] = ()


class ProviderEvidenceQueriesPort(Protocol):
    """Return candidate rows; no freshness, trust, or completeness verdicts."""

    async def candidates(
        self, query: ReusableEvidenceQuery
    ) -> tuple[ProviderEvidenceCandidateSet, ...]: ...
