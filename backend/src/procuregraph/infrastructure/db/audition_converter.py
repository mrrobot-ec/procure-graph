"""Anti-corruption conversion for audition evidence."""

from __future__ import annotations

from typing import cast
from uuid import UUID

from procuregraph.application.ports.records import AuditionEvidence
from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.shared.ids import AttemptId, MissionId, OfferId, ProviderId, TaskId
from procuregraph.domain.shared.money import Money
from procuregraph.domain.shared.quality import BasisPoints
from procuregraph.infrastructure.db.row_types import PersistenceRow


def from_domain(evidence: AuditionEvidence) -> dict[str, object]:
    return {
        "id": evidence.id,
        "mission_id": evidence.mission_id,
        "task_id": evidence.task_id,
        "provider_id": evidence.provider_id,
        "offer_id": evidence.offer_id,
        "attempt_id": evidence.attempt_id,
        "evidence_class": evidence.evidence_class.value,
        "quality_bp": evidence.quality.value,
        "latency_ms": evidence.latency_ms,
        "cost_minor": evidence.cost.amount_minor,
        "raw_samples": list(evidence.raw_samples),
    }


def to_domain(row: PersistenceRow) -> AuditionEvidence:
    attempt = cast(UUID | None, row["attempt_id"])
    return AuditionEvidence(
        id=cast(UUID, row["id"]),
        mission_id=MissionId(cast(UUID, row["mission_id"])),
        task_id=TaskId(cast(UUID, row["task_id"])),
        provider_id=ProviderId(cast(str, row["provider_id"])),
        offer_id=OfferId(cast(UUID, row["offer_id"])),
        attempt_id=AttemptId(attempt) if attempt is not None else None,
        evidence_class=EvidenceClass(cast(str, row["evidence_class"])),
        quality=BasisPoints(cast(int, row["quality_bp"])),
        latency_ms=cast(int, row["latency_ms"]),
        cost=Money(cast(int, row["cost_minor"]), "USD"),
        raw_samples=tuple(cast(list[str], row["raw_samples"])),
    )


__all__ = ["from_domain", "to_domain"]
