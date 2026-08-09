"""Deterministic scoring: floor-first rejection, then risk-adjusted cost."""

from procuregraph.domain.scoring.errors import InvalidScoringPolicyError, ScoringError
from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.scoring.policy_version import ScoringPolicyVersion
from procuregraph.domain.scoring.scorer import (
    CandidateScore,
    FloorRejection,
    ScoringCandidate,
    ScoringOutcome,
    score,
)
from procuregraph.domain.scoring.terms import (
    CostTerm,
    DeadlineMissTerm,
    DriftTerm,
    MoneyCoefficient,
    Provenance,
    PurchasePriceTerm,
    RateCoefficient,
    RetryCostTerm,
    RiskTerm,
)

__all__ = [
    "CandidateScore",
    "CostTerm",
    "DeadlineMissTerm",
    "DriftTerm",
    "EvidenceClass",
    "FloorRejection",
    "InvalidScoringPolicyError",
    "MoneyCoefficient",
    "Provenance",
    "PurchasePriceTerm",
    "RateCoefficient",
    "RetryCostTerm",
    "RiskTerm",
    "ScoringCandidate",
    "ScoringError",
    "ScoringOutcome",
    "ScoringPolicyVersion",
    "score",
]
