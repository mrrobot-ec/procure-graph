"""Shared builders for scoring-domain tests: the spec §4 provider table."""

from uuid import NAMESPACE_DNS, uuid5

from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.scoring.policy_version import ScoringPolicyVersion
from procuregraph.domain.scoring.scorer import ScoringCandidate
from procuregraph.domain.scoring.terms import (
    DriftTerm,
    Provenance,
    PurchasePriceTerm,
    RateCoefficient,
    RetryCostTerm,
    RiskTerm,
)
from procuregraph.domain.shared.ids import OfferId, ProviderId
from procuregraph.domain.shared.money import Money
from procuregraph.domain.shared.quality import BasisPoints

POLICY = ScoringPolicyVersion(version="scoring-v1", content_hash="sha256:demo")
FLOOR = BasisPoints(9500)


def usd(amount: int) -> Money:
    return Money(amount, "USD")


def candidate(
    provider: str,
    quality_bp: int,
    evidence: EvidenceClass,
    price_minor: int,
    risk_terms: tuple[RiskTerm, ...] = (),
) -> ScoringCandidate:
    return ScoringCandidate(
        provider_id=ProviderId(provider),
        offer_id=OfferId(uuid5(NAMESPACE_DNS, provider)),
        measured_quality=BasisPoints(quality_bp),
        evidence_class=evidence,
        purchase_price=PurchasePriceTerm(price=usd(price_minor)),
        risk_terms=risk_terms,
    )


def exactflow() -> ScoringCandidate:
    """Incumbent: $18.00 measured_production, 2% retry risk → ~$18.36."""
    retry = RetryCostTerm(
        probability=RateCoefficient(BasisPoints(200), Provenance.HISTORICAL_VERIFIED_OUTCOMES),
        retry_price=usd(1800),
    )
    return candidate("exactflow", 9800, EvidenceClass.MEASURED_PRODUCTION, 1800, (retry,))


def budgetflow() -> ScoringCandidate:
    """$4.00 but 89.00% quality — below the 95.00% floor."""
    return candidate("budgetflow", 8900, EvidenceClass.MEASURED_PRODUCTION, 400)


def legacybatch() -> ScoringCandidate:
    """$12.00 measured_trial with a 2.5% trial-to-production drift → $12.30."""
    drift = DriftTerm(
        rate=RateCoefficient(BasisPoints(250), Provenance.COLD_START_DEFAULT),
        base_price=usd(1200),
    )
    return candidate("legacybatch", 9600, EvidenceClass.MEASURED_TRIAL, 1200, (drift,))
