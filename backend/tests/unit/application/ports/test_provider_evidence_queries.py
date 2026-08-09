"""Cross-mission evidence ports expose candidates, not business-policy verdicts."""

from datetime import UTC, datetime
from uuid import UUID

from procuregraph.application.ports.provider_evidence_queries import (
    AuditionEventProof,
    ProviderEvidenceCandidate,
    ProviderEvidenceCandidateSet,
    ProviderEvidenceProfile,
    ReusableEvidenceQuery,
    VerificationEventProof,
)
from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.shared.ids import MissionId, ProviderId, TaskId
from procuregraph.domain.shared.money import Money
from procuregraph.domain.shared.quality import BasisPoints


def test_candidate_value_objects_keep_profile_and_raw_ledger_provenance() -> None:
    now = datetime(2026, 8, 8, tzinfo=UTC)
    source = MissionId(UUID(int=1))
    target = MissionId(UUID(int=2))
    provider = ProviderId("exactflow")
    profile = ProviderEvidenceProfile("process_support_ticket_batch", 1000, 300, (provider,))
    candidate = ProviderEvidenceCandidate(
        audition_id=UUID(int=3),
        source_task_id=TaskId(UUID(int=4)),
        provider_id=provider,
        evidence_class=EvidenceClass.MEASURED_PRODUCTION,
        quality=BasisPoints(9800),
        latency_ms=250,
        cost=Money(5, "USD"),
        observed_at=now,
        event_proof=AuditionEventProof(17, now, {"provider_id": "exactflow"}),
    )
    candidate_set = ProviderEvidenceCandidateSet(
        source,
        "completed",
        profile,
        (provider,),
        (VerificationEventProof(31, now),),
        (candidate,),
    )
    query = ReusableEvidenceQuery(target, profile, now, source, (candidate.audition_id,))

    assert query.profile.provider_ids == candidate_set.source_provider_ids
    assert candidate_set.verifications[0].seq == 31
    assert candidate_set.auditions[0].event_proof == candidate.event_proof
