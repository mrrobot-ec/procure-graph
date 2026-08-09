"""Scorer: floor-first ordering, term-by-term totals, drift adjustment, determinism.

Pins the product-spec §4 provider table: BudgetFlow floor-rejected before any
cost math; LegacyBatch ($12.30 risk-adjusted) beats the incumbent ExactFlow
($18.36); every term surfaced numerically with provenance labels.
"""

import dataclasses

from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.scoring.scorer import FloorRejection, score
from procuregraph.domain.scoring.terms import PurchasePriceTerm
from procuregraph.domain.shared.quality import BasisPoints
from tests.unit.domain.scoring.conftest import (
    FLOOR,
    POLICY,
    budgetflow,
    candidate,
    exactflow,
    legacybatch,
    usd,
)


class TestTheDemoTournament:
    def test_legacybatch_wins_on_risk_adjusted_cost(self) -> None:
        outcome = score([exactflow(), budgetflow(), legacybatch()], FLOOR, POLICY)
        assert outcome.policy is POLICY
        winner = outcome.winner
        assert winner is not None
        assert winner.provider_id == "legacybatch"
        assert winner.risk_adjusted_cost == usd(1230)
        assert winner.evidence_class is EvidenceClass.MEASURED_TRIAL

    def test_budgetflow_is_floor_rejected_before_any_cost_comparison(self) -> None:
        outcome = score([exactflow(), budgetflow(), legacybatch()], FLOOR, POLICY)
        assert outcome.rejected == (
            FloorRejection(
                provider_id=budgetflow().provider_id,
                offer_id=budgetflow().offer_id,
                measured_quality=BasisPoints(8900),
                floor=FLOOR,
            ),
        )
        assert "budgetflow" not in [entry.provider_id for entry in outcome.ranked]
        assert not any(hasattr(rejection, "risk_adjusted_cost") for rejection in outcome.rejected)

    def test_the_cheapest_raw_price_does_not_win_the_floor_decides_first(self) -> None:
        outcome = score([exactflow(), budgetflow(), legacybatch()], FLOOR, POLICY)
        cheapest_raw = min(
            [exactflow(), budgetflow(), legacybatch()],
            key=lambda c: c.purchase_price.price.amount_minor,
        )
        assert cheapest_raw.provider_id == "budgetflow"
        winner = outcome.winner
        assert winner is not None
        assert winner.provider_id != "budgetflow"

    def test_the_incumbent_cost_is_built_term_by_term(self) -> None:
        outcome = score([exactflow()], FLOOR, POLICY)
        (entry,) = outcome.ranked
        assert entry.risk_adjusted_cost == usd(1836)
        purchase, retry = entry.terms
        assert purchase.amount() == usd(1800)
        assert retry.amount() == usd(36)


class TestDriftAdjustment:
    def test_trial_evidence_pays_a_drift_penalty_production_does_not(self) -> None:
        trial = legacybatch()
        production = dataclasses.replace(
            trial,
            evidence_class=EvidenceClass.MEASURED_PRODUCTION,
            risk_terms=(),
        )
        trial_score = score([trial], FLOOR, POLICY).ranked[0]
        production_score = score([production], FLOOR, POLICY).ranked[0]
        assert trial_score.risk_adjusted_cost == usd(1230)
        assert production_score.risk_adjusted_cost == usd(1200)

    def test_drift_can_flip_a_ranking(self) -> None:
        trial = legacybatch()
        slightly_pricier_production = candidate(
            "steadyflow", 9700, EvidenceClass.MEASURED_PRODUCTION, 1220
        )
        outcome = score([trial, slightly_pricier_production], FLOOR, POLICY)
        winner = outcome.winner
        assert winner is not None
        assert winner.provider_id == "steadyflow"


class TestDeterminism:
    def test_input_order_never_changes_the_ranking(self) -> None:
        forward = score([exactflow(), budgetflow(), legacybatch()], FLOOR, POLICY)
        backward = score([legacybatch(), budgetflow(), exactflow()], FLOOR, POLICY)
        assert [e.provider_id for e in forward.ranked] == [e.provider_id for e in backward.ranked]

    def test_cost_ties_break_by_provider_id(self) -> None:
        first = candidate("aflow", 9600, EvidenceClass.MEASURED_PRODUCTION, 1200)
        second = candidate("bflow", 9600, EvidenceClass.MEASURED_PRODUCTION, 1200)
        outcome = score([second, first], FLOOR, POLICY)
        assert [e.provider_id for e in outcome.ranked] == ["aflow", "bflow"]


class TestEdges:
    def test_no_candidates_means_no_winner(self) -> None:
        outcome = score([], FLOOR, POLICY)
        assert outcome.winner is None
        assert outcome.ranked == ()
        assert outcome.rejected == ()

    def test_all_rejected_means_no_winner(self) -> None:
        outcome = score([budgetflow()], FLOOR, POLICY)
        assert outcome.winner is None
        assert len(outcome.rejected) == 1

    def test_quality_exactly_at_the_floor_passes(self) -> None:
        at_floor = candidate("edgeflow", 9500, EvidenceClass.MEASURED_PRODUCTION, 1000)
        outcome = score([at_floor], FLOOR, POLICY)
        assert outcome.rejected == ()
        assert outcome.winner is not None

    def test_a_candidate_with_no_risk_terms_costs_its_price(self) -> None:
        plain = candidate("plainflow", 9800, EvidenceClass.MEASURED_PRODUCTION, 700)
        outcome = score([plain], FLOOR, POLICY)
        (entry,) = outcome.ranked
        assert entry.risk_adjusted_cost == usd(700)
        assert entry.terms == (PurchasePriceTerm(price=usd(700)),)
