"""decide_evidence_plan: every branch of the deterministic beat-2 decision."""

from procuregraph.domain.mandate.evidence_plan import (
    DeadlineImpact,
    EvidenceDecisionInput,
    EvidenceFreshness,
    EvidencePlanDecision,
    decide_evidence_plan,
)
from procuregraph.domain.shared.money import Money


def usd(amount: int) -> Money:
    return Money(amount, "USD")


def facts(
    improvement: int = 600,
    cost: int = 7,
    freshness: EvidenceFreshness = EvidenceFreshness.STALE_OR_MISSING,
    deadline_impact: DeadlineImpact = DeadlineImpact.ACCEPTABLE,
    audition_allowed: bool = True,
) -> EvidenceDecisionInput:
    return EvidenceDecisionInput(
        expected_price_improvement=usd(improvement),
        audition_cost=usd(cost),
        freshness=freshness,
        deadline_impact=deadline_impact,
        audition_allowed=audition_allowed,
    )


def test_decisions_are_lowercase_strings_mirroring_the_db_check() -> None:
    assert [d.value for d in EvidencePlanDecision] == ["run_audition", "reuse", "skip"]


def test_the_decision_facts_are_lowercase_strings() -> None:
    assert [f.value for f in EvidenceFreshness] == ["fresh_on_file", "stale_or_missing"]
    assert [d.value for d in DeadlineImpact] == ["acceptable", "unacceptable"]


def test_fresh_evidence_on_file_means_reuse_without_paying_again() -> None:
    plan = decide_evidence_plan(facts(freshness=EvidenceFreshness.FRESH_ON_FILE))
    assert plan.decision is EvidencePlanDecision.REUSE


def test_the_demo_beat_expected_improvement_dwarfs_audition_cost_so_run_audition() -> None:
    plan = decide_evidence_plan(facts())
    assert plan.decision is EvidencePlanDecision.RUN_AUDITION
    assert plan.facts.expected_price_improvement == usd(600)
    assert plan.facts.audition_cost == usd(7)


def test_unacceptable_deadline_impact_means_skip_even_when_improvement_pays() -> None:
    plan = decide_evidence_plan(facts(deadline_impact=DeadlineImpact.UNACCEPTABLE))
    assert plan.decision is EvidencePlanDecision.SKIP


def test_reuse_only_mandate_skips_when_no_fresh_evidence_exists() -> None:
    plan = decide_evidence_plan(facts(audition_allowed=False))
    assert plan.decision is EvidencePlanDecision.SKIP


def test_improvement_not_exceeding_cost_means_skip() -> None:
    assert decide_evidence_plan(facts(improvement=7, cost=7)).decision is (
        EvidencePlanDecision.SKIP
    )
    assert decide_evidence_plan(facts(improvement=3, cost=7)).decision is (
        EvidencePlanDecision.SKIP
    )


def test_the_plan_records_the_facts_it_was_derived_from() -> None:
    derived_from = facts(
        improvement=1,
        cost=2,
        freshness=EvidenceFreshness.STALE_OR_MISSING,
        deadline_impact=DeadlineImpact.UNACCEPTABLE,
    )
    assert decide_evidence_plan(derived_from).facts == derived_from
