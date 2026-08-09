"""EvidencePlan VO and the deterministic pre-audition decision (product spec beat 2).

Governing rule: buy additional evidence only while its expected decision value
exceeds its cost and delay; reuse fresh evidence instead of paying twice.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from procuregraph.domain.shared.money import Money


class EvidencePlanDecision(StrEnum):
    RUN_AUDITION = "run_audition"
    REUSE = "reuse"
    SKIP = "skip"


class EvidenceFreshness(StrEnum):
    FRESH_ON_FILE = "fresh_on_file"
    STALE_OR_MISSING = "stale_or_missing"


class DeadlineImpact(StrEnum):
    ACCEPTABLE = "acceptable"
    UNACCEPTABLE = "unacceptable"


@dataclass(frozen=True)
class EvidenceDecisionInput:
    """The four beat-2 facts the audition decision is derived from."""

    expected_price_improvement: Money
    audition_cost: Money
    freshness: EvidenceFreshness
    deadline_impact: DeadlineImpact
    audition_allowed: bool = True


@dataclass(frozen=True)
class EvidencePlan:
    """The deterministic evidence decision plus the facts it was derived from."""

    decision: EvidencePlanDecision
    facts: EvidenceDecisionInput


def decide_evidence_plan(facts: EvidenceDecisionInput) -> EvidencePlan:
    """Decide run_audition | reuse | skip from the typed beat-2 facts."""
    if facts.freshness is EvidenceFreshness.FRESH_ON_FILE:
        decision = EvidencePlanDecision.REUSE
    elif (
        facts.audition_allowed
        and facts.expected_price_improvement > facts.audition_cost
        and facts.deadline_impact is DeadlineImpact.ACCEPTABLE
    ):
        decision = EvidencePlanDecision.RUN_AUDITION
    else:
        decision = EvidencePlanDecision.SKIP
    return EvidencePlan(decision=decision, facts=facts)
