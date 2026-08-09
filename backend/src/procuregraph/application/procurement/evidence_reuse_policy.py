"""Authoritative pure policy for safe cross-mission evidence reuse."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from procuregraph.application.ports.provider_evidence_queries import (
    AuditionEventProof,
    ProviderEvidenceCandidate,
    ProviderEvidenceCandidateSet,
    ReusableAuditionEvidence,
    ReusableEvidenceQuery,
    ReusableEvidenceSet,
)
from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.shared.ids import ProviderId

PROVIDER_EVIDENCE_MAX_AGE = timedelta(hours=24)
_REUSABLE_CLASSES = frozenset((EvidenceClass.MEASURED_PRODUCTION, EvidenceClass.MEASURED_TRIAL))


@dataclass(frozen=True, slots=True)
class EvidenceReusePolicy:
    """Freshness, provenance, trust tier, and exact-set completeness in pure code."""

    max_age: timedelta = PROVIDER_EVIDENCE_MAX_AGE

    def __post_init__(self) -> None:
        if self.max_age <= timedelta(0):
            raise ValueError("evidence reuse max_age must be positive")

    def select(
        self,
        query: ReusableEvidenceQuery,
        candidates: tuple[ProviderEvidenceCandidateSet, ...],
    ) -> ReusableEvidenceSet | None:
        expected_providers = tuple(query.profile.provider_ids)
        if not expected_providers:
            return None
        for source in candidates:
            selected = self._select_source(query, source, expected_providers)
            if selected is not None:
                return selected
        return None

    def _select_source(
        self,
        query: ReusableEvidenceQuery,
        source: ProviderEvidenceCandidateSet,
        expected_providers: tuple[ProviderId, ...],
    ) -> ReusableEvidenceSet | None:
        if not _source_matches(query, source, expected_providers):
            return None
        verification = max(
            (item for item in source.verifications if item.occurred_at <= query.as_of),
            key=lambda item: item.seq,
            default=None,
        )
        if verification is None:
            return None
        by_provider: dict[ProviderId, ReusableAuditionEvidence] = {}
        for candidate in source.auditions:
            reusable = self._accept_audition(query, source, candidate)
            if reusable is not None:
                by_provider.setdefault(candidate.provider_id, reusable)
        if set(by_provider) != set(expected_providers):
            return None
        ordered = tuple(by_provider[provider_id] for provider_id in expected_providers)
        if any(item.observed_at > verification.occurred_at for item in ordered):
            return None
        if query.audition_ids and {item.audition_id for item in ordered} != set(query.audition_ids):
            return None
        return ReusableEvidenceSet(source.source_mission_id, verification.seq, ordered)

    def _accept_audition(
        self,
        query: ReusableEvidenceQuery,
        source: ProviderEvidenceCandidateSet,
        candidate: ProviderEvidenceCandidate,
    ) -> ReusableAuditionEvidence | None:
        proof = candidate.event_proof
        if candidate.evidence_class not in _REUSABLE_CLASSES or proof is None:
            return None
        if not (query.as_of - self.max_age < candidate.observed_at <= query.as_of):
            return None
        if proof.occurred_at > query.as_of or not _proof_matches(candidate, proof):
            return None
        return ReusableAuditionEvidence(
            audition_id=candidate.audition_id,
            source_mission_id=source.source_mission_id,
            source_task_id=candidate.source_task_id,
            provider_id=candidate.provider_id,
            evidence_class=candidate.evidence_class,
            quality=candidate.quality,
            latency_ms=candidate.latency_ms,
            cost=candidate.cost,
            observed_at=candidate.observed_at,
            source_event_seq=proof.seq,
        )


def _proof_matches(candidate: ProviderEvidenceCandidate, proof: AuditionEventProof) -> bool:
    payload = proof.payload
    return (
        payload.get("provider_id") == str(candidate.provider_id)
        and payload.get("evidence_class") == candidate.evidence_class.value
        and _exact_int(payload.get("quality_bp"), candidate.quality.value)
        and _exact_int(payload.get("latency_ms"), candidate.latency_ms)
        and _exact_int(payload.get("cost_minor"), candidate.cost.amount_minor)
    )


def _exact_int(value: object, expected: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value == expected


def _source_matches(
    query: ReusableEvidenceQuery,
    source: ProviderEvidenceCandidateSet,
    expected_providers: tuple[ProviderId, ...],
) -> bool:
    source_pin_matches = (
        query.source_mission_id is None or source.source_mission_id == query.source_mission_id
    )
    provider_set_matches = len(source.source_provider_ids) == len(expected_providers) and set(
        source.source_provider_ids
    ) == set(expected_providers)
    return (
        source.source_mission_id != query.target_mission_id
        and source_pin_matches
        and source.source_status == "completed"
        and source.profile == query.profile
        and provider_set_matches
    )


__all__ = ["PROVIDER_EVIDENCE_MAX_AGE", "EvidenceReusePolicy"]
