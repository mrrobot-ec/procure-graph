"""One dataclass per risk-adjusted-cost term; every coefficient carries provenance.

risk_adjusted_cost = purchase_price + retry_probability * retry_price
+ deadline_miss_probability * sla_penalty + trial_to_production_drift.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import ClassVar

from procuregraph.domain.shared.money import Money
from procuregraph.domain.shared.quality import MAX_BASIS_POINTS, BasisPoints


class Provenance(StrEnum):
    MANDATE = "mandate"
    ORG_POLICY = "org_policy"
    HISTORICAL_VERIFIED_OUTCOMES = "historical_verified_outcomes"
    COLD_START_DEFAULT = "cold_start_default"


@dataclass(frozen=True)
class RateCoefficient:
    """A probability/rate in basis points, labeled with where it came from."""

    rate: BasisPoints
    provenance: Provenance


@dataclass(frozen=True)
class MoneyCoefficient:
    """A configured money amount, labeled with where it came from."""

    amount: Money
    provenance: Provenance


@dataclass(frozen=True)
class PurchasePriceTerm:
    """The offer's purchase price — the base term of the cost."""

    name: ClassVar[str] = "purchase_price"

    price: Money

    def amount(self) -> Money:
        return self.price


@dataclass(frozen=True)
class RetryCostTerm:
    """Observed retry probability * retry price."""

    name: ClassVar[str] = "expected_retry_cost"

    probability: RateCoefficient
    retry_price: Money

    def amount(self) -> Money:
        return _share(self.retry_price, self.probability.rate)


@dataclass(frozen=True)
class DeadlineMissTerm:
    """Deadline-miss probability * configured SLA penalty."""

    name: ClassVar[str] = "expected_sla_penalty"

    probability: RateCoefficient
    sla_penalty: MoneyCoefficient

    def amount(self) -> Money:
        return _share(self.sla_penalty.amount, self.probability.rate)


@dataclass(frozen=True)
class DriftTerm:
    """Trial-to-production drift adjustment as a rate on the purchase price."""

    name: ClassVar[str] = "trial_to_production_drift"

    rate: RateCoefficient
    base_price: Money

    def amount(self) -> Money:
        return _share(self.base_price, self.rate.rate)


type RiskTerm = RetryCostTerm | DeadlineMissTerm | DriftTerm
type CostTerm = PurchasePriceTerm | RiskTerm


def _share(money: Money, rate: BasisPoints) -> Money:
    """Deterministic basis-point share, rounded half up in minor units."""
    half = MAX_BASIS_POINTS // 2
    minor = (money.amount_minor * rate.value + half) // MAX_BASIS_POINTS
    return Money(minor, money.currency)
