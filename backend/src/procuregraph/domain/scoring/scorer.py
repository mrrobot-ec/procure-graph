"""Deterministic scorer: floor-reject BEFORE any cost comparison, then rank by
risk-adjusted cost with a full term breakdown (product spec §4, beat 4)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from functools import reduce

from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.scoring.policy_version import ScoringPolicyVersion
from procuregraph.domain.scoring.terms import CostTerm, PurchasePriceTerm, RiskTerm
from procuregraph.domain.shared.ids import OfferId, ProviderId
from procuregraph.domain.shared.money import Money
from procuregraph.domain.shared.quality import BasisPoints


@dataclass(frozen=True)
class ScoringCandidate:
    """One offer with measured evidence and its pre-built cost terms."""

    provider_id: ProviderId
    offer_id: OfferId
    measured_quality: BasisPoints
    evidence_class: EvidenceClass
    purchase_price: PurchasePriceTerm
    risk_terms: tuple[RiskTerm, ...]


@dataclass(frozen=True)
class FloorRejection:
    """A candidate rejected below the quality floor — deliberately cost-free."""

    provider_id: ProviderId
    offer_id: OfferId
    measured_quality: BasisPoints
    floor: BasisPoints


@dataclass(frozen=True)
class CandidateScore:
    """A floor-passing candidate's risk-adjusted cost with its term breakdown."""

    provider_id: ProviderId
    offer_id: OfferId
    evidence_class: EvidenceClass
    risk_adjusted_cost: Money
    terms: tuple[CostTerm, ...]


@dataclass(frozen=True)
class ScoringOutcome:
    """Rejections plus the cost-ascending ranking, under a pinned policy version."""

    policy: ScoringPolicyVersion
    rejected: tuple[FloorRejection, ...]
    ranked: tuple[CandidateScore, ...]

    @property
    def winner(self) -> CandidateScore | None:
        return self.ranked[0] if self.ranked else None


def score(
    candidates: Sequence[ScoringCandidate],
    quality_floor: BasisPoints,
    policy: ScoringPolicyVersion,
) -> ScoringOutcome:
    """Apply the floor first, then rank survivors by risk-adjusted cost."""
    rejected: list[FloorRejection] = []
    scored: list[CandidateScore] = []
    for candidate in candidates:
        if candidate.measured_quality < quality_floor:
            rejected.append(
                FloorRejection(
                    provider_id=candidate.provider_id,
                    offer_id=candidate.offer_id,
                    measured_quality=candidate.measured_quality,
                    floor=quality_floor,
                )
            )
            continue
        scored.append(_score_candidate(candidate))
    ranked = sorted(
        scored, key=lambda entry: (entry.risk_adjusted_cost.amount_minor, entry.provider_id)
    )
    return ScoringOutcome(policy=policy, rejected=tuple(rejected), ranked=tuple(ranked))


def _score_candidate(candidate: ScoringCandidate) -> CandidateScore:
    terms: tuple[CostTerm, ...] = (candidate.purchase_price, *candidate.risk_terms)
    cost = reduce(
        lambda total, term: total + term.amount(),
        candidate.risk_terms,
        candidate.purchase_price.amount(),
    )
    return CandidateScore(
        provider_id=candidate.provider_id,
        offer_id=candidate.offer_id,
        evidence_class=candidate.evidence_class,
        risk_adjusted_cost=cost,
        terms=terms,
    )
