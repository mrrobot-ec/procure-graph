"""Measured audition persistence record."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.shared.ids import AttemptId, MissionId, OfferId, ProviderId, TaskId
from procuregraph.domain.shared.money import Money
from procuregraph.domain.shared.quality import BasisPoints


@dataclass(frozen=True)
class AuditionEvidence:
    id: UUID
    mission_id: MissionId
    task_id: TaskId
    provider_id: ProviderId
    offer_id: OfferId
    evidence_class: EvidenceClass
    quality: BasisPoints
    latency_ms: int
    cost: Money
    attempt_id: AttemptId | None = None
    raw_samples: tuple[str, ...] = ()
