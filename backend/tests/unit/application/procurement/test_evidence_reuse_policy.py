"""Evidence reuse policy is the sole authority for freshness, trust, and completeness."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from procuregraph.application.ports.provider_evidence_queries import (
    AuditionEventProof,
    ProviderEvidenceCandidate,
    ProviderEvidenceCandidateSet,
    ProviderEvidenceProfile,
    ReusableEvidenceQuery,
    VerificationEventProof,
)
from procuregraph.application.procurement.evidence_reuse_policy import (
    PROVIDER_EVIDENCE_MAX_AGE,
    EvidenceReusePolicy,
)
from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.shared.ids import MissionId, ProviderId, TaskId
from procuregraph.domain.shared.money import Money
from procuregraph.domain.shared.quality import BasisPoints

NOW = datetime(2026, 8, 8, 12, tzinfo=UTC)
SOURCE = MissionId(UUID(int=1))
TARGET = MissionId(UUID(int=2))
PROVIDERS = (ProviderId("a"), ProviderId("b"))
PROFILE = ProviderEvidenceProfile("support", 1000, 300, PROVIDERS)


def audition(provider: ProviderId, uid: int) -> ProviderEvidenceCandidate:
    proof = {
        "provider_id": str(provider),
        "evidence_class": "measured_production",
        "quality_bp": 9700,
        "latency_ms": 900,
        "cost_minor": 5,
    }
    return ProviderEvidenceCandidate(
        UUID(int=uid),
        TaskId(UUID(int=uid + 10)),
        provider,
        EvidenceClass.MEASURED_PRODUCTION,
        BasisPoints(9700),
        900,
        Money(5, "USD"),
        NOW - timedelta(hours=1),
        AuditionEventProof(uid + 20, NOW - timedelta(minutes=50), proof),
    )


def source_set() -> ProviderEvidenceCandidateSet:
    return ProviderEvidenceCandidateSet(
        SOURCE,
        "completed",
        PROFILE,
        PROVIDERS,
        (
            VerificationEventProof(39, NOW + timedelta(minutes=1)),
            VerificationEventProof(40, NOW - timedelta(minutes=1)),
        ),
        (audition(PROVIDERS[0], 3), audition(PROVIDERS[1], 4)),
    )


def query(**changes) -> ReusableEvidenceQuery:
    base = ReusableEvidenceQuery(TARGET, PROFILE, NOW)
    return replace(base, **changes)


def test_policy_accepts_exact_recent_measured_evidence_and_latest_visible_verification() -> None:
    result = EvidenceReusePolicy().select(query(), (source_set(),))

    assert result is not None
    assert result.source_mission_id == SOURCE
    assert result.verification_event_seq == 40
    assert tuple(item.provider_id for item in result.auditions) == PROVIDERS
    assert result.auditions[0].source_event_seq == 23
    assert timedelta(hours=24) == PROVIDER_EVIDENCE_MAX_AGE


@pytest.mark.parametrize(
    "candidate_query,candidate_source",
    [
        (query(), replace(source_set(), source_mission_id=TARGET)),
        (query(source_mission_id=MissionId(UUID(int=9))), source_set()),
        (query(), replace(source_set(), source_status="failed")),
        (query(), replace(source_set(), profile=replace(PROFILE, quantity=999))),
        (query(), replace(source_set(), source_provider_ids=(PROVIDERS[0],))),
        (query(), replace(source_set(), source_provider_ids=(PROVIDERS[0], PROVIDERS[0]))),
        (query(), replace(source_set(), verifications=())),
        (
            query(),
            replace(
                source_set(),
                verifications=(VerificationEventProof(41, NOW + timedelta(seconds=1)),),
            ),
        ),
        (
            query(),
            replace(
                source_set(),
                verifications=(VerificationEventProof(41, NOW - timedelta(hours=2)),),
            ),
        ),
        (query(), replace(source_set(), auditions=(audition(PROVIDERS[0], 3),))),
        (query(audition_ids=(UUID(int=99),)), source_set()),
    ],
)
def test_policy_rejects_wrong_source_profile_provider_set_verification_or_pins(
    candidate_query: ReusableEvidenceQuery,
    candidate_source: ProviderEvidenceCandidateSet,
) -> None:
    assert EvidenceReusePolicy().select(candidate_query, (candidate_source,)) is None


@pytest.mark.parametrize(
    "bad",
    [
        replace(audition(PROVIDERS[0], 3), evidence_class=EvidenceClass.PROVIDER_CLAIM),
        replace(audition(PROVIDERS[0], 3), event_proof=None),
        replace(audition(PROVIDERS[0], 3), observed_at=NOW - timedelta(hours=24)),
        replace(audition(PROVIDERS[0], 3), observed_at=NOW + timedelta(microseconds=1)),
        replace(
            audition(PROVIDERS[0], 3),
            event_proof=replace(
                audition(PROVIDERS[0], 3).event_proof,  # type: ignore[arg-type]
                occurred_at=NOW + timedelta(microseconds=1),
            ),
        ),
    ],
)
def test_policy_rejects_untrusted_unproved_stale_or_future_auditions(
    bad: ProviderEvidenceCandidate,
) -> None:
    source = replace(source_set(), auditions=(bad, audition(PROVIDERS[1], 4)))
    assert EvidenceReusePolicy().select(query(), (source,)) is None


@pytest.mark.parametrize(
    "field,value",
    [
        ("provider_id", "spoof"),
        ("evidence_class", "provider_claim"),
        ("quality_bp", True),
        ("latency_ms", 901),
        ("cost_minor", 6),
    ],
)
def test_policy_rejects_any_event_row_drift(field: str, value: object) -> None:
    candidate = audition(PROVIDERS[0], 3)
    assert candidate.event_proof is not None
    payload = dict(candidate.event_proof.payload)
    payload[field] = value
    bad = replace(candidate, event_proof=replace(candidate.event_proof, payload=payload))
    source = replace(source_set(), auditions=(bad, audition(PROVIDERS[1], 4)))

    assert EvidenceReusePolicy().select(query(), (source,)) is None


def test_policy_skips_bad_candidates_and_keeps_first_eligible_row_per_provider() -> None:
    bad = replace(audition(PROVIDERS[0], 9), evidence_class=EvidenceClass.PROVIDER_CLAIM)
    source = replace(
        source_set(), auditions=(bad, audition(PROVIDERS[0], 3), audition(PROVIDERS[1], 4))
    )

    result = EvidenceReusePolicy().select(
        query(), (replace(source, source_status="failed"), source)
    )

    assert result is not None
    assert result.auditions[0].audition_id == UUID(int=3)


def test_empty_target_provider_set_and_non_positive_window_fail_closed() -> None:
    empty_profile = replace(PROFILE, provider_ids=())
    assert EvidenceReusePolicy().select(query(profile=empty_profile), (source_set(),)) is None
    with pytest.raises(ValueError, match="positive"):
        EvidenceReusePolicy(timedelta(0))
