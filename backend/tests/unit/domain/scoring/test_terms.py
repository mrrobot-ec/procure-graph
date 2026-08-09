"""Every cost term computes its exact minor-unit amount with labeled coefficients."""

from procuregraph.domain.scoring.terms import (
    DeadlineMissTerm,
    DriftTerm,
    MoneyCoefficient,
    Provenance,
    PurchasePriceTerm,
    RateCoefficient,
    RetryCostTerm,
)
from procuregraph.domain.shared.quality import BasisPoints
from tests.unit.domain.scoring.conftest import usd


def test_the_purchase_price_term_is_the_price_itself() -> None:
    term = PurchasePriceTerm(price=usd(1200))
    assert term.amount() == usd(1200)
    assert term.name == "purchase_price"


def test_the_retry_term_is_probability_times_retry_price() -> None:
    term = RetryCostTerm(
        probability=RateCoefficient(BasisPoints(200), Provenance.HISTORICAL_VERIFIED_OUTCOMES),
        retry_price=usd(1800),
    )
    assert term.amount() == usd(36)
    assert term.probability.provenance is Provenance.HISTORICAL_VERIFIED_OUTCOMES
    assert term.name == "expected_retry_cost"


def test_the_deadline_term_is_probability_times_configured_penalty() -> None:
    term = DeadlineMissTerm(
        probability=RateCoefficient(BasisPoints(1000), Provenance.MANDATE),
        sla_penalty=MoneyCoefficient(usd(500), Provenance.ORG_POLICY),
    )
    assert term.amount() == usd(50)
    assert term.probability.provenance is Provenance.MANDATE
    assert term.sla_penalty.provenance is Provenance.ORG_POLICY
    assert term.name == "expected_sla_penalty"


def test_the_drift_term_is_a_rate_on_the_purchase_price() -> None:
    term = DriftTerm(
        rate=RateCoefficient(BasisPoints(250), Provenance.COLD_START_DEFAULT),
        base_price=usd(1200),
    )
    assert term.amount() == usd(30)
    assert term.rate.provenance is Provenance.COLD_START_DEFAULT
    assert term.name == "trial_to_production_drift"


def test_shares_round_half_up_deterministically() -> None:
    exactly_half = RetryCostTerm(
        probability=RateCoefficient(BasisPoints(5000), Provenance.COLD_START_DEFAULT),
        retry_price=usd(33),
    )
    assert exactly_half.amount() == usd(17)
    below_half = RetryCostTerm(
        probability=RateCoefficient(BasisPoints(3333), Provenance.COLD_START_DEFAULT),
        retry_price=usd(100),
    )
    assert below_half.amount() == usd(33)


def test_a_zero_rate_contributes_nothing() -> None:
    term = DriftTerm(
        rate=RateCoefficient(BasisPoints(0), Provenance.COLD_START_DEFAULT),
        base_price=usd(1200),
    )
    assert term.amount() == usd(0)


def test_provenance_is_the_four_label_vocabulary() -> None:
    assert [p.value for p in Provenance] == [
        "mandate",
        "org_policy",
        "historical_verified_outcomes",
        "cold_start_default",
    ]
