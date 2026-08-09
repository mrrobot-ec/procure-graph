"""Anti-corruption conversion for the mandate aggregate."""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast
from uuid import UUID

from procuregraph.domain.mandate.mandate import Mandate
from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.domain.shared.ids import MissionId
from procuregraph.domain.shared.money import Money
from procuregraph.domain.shared.quality import BasisPoints
from procuregraph.infrastructure.db.row_types import PersistenceRow


def from_domain(mandate: Mandate) -> dict[str, object]:
    """Flatten a mandate into migration 0001's compiled JSON representation."""
    compiled: dict[str, object] = {
        "objective": mandate.objective,
        "quantity": mandate.quantity,
        "minimum_quality_bp": mandate.minimum_quality.value,
        "deadline_seconds": mandate.deadline_seconds,
        "total_budget_minor": mandate.budget.amount_minor,
        "pool_benchmark_minor": mandate.pool_benchmark.amount_minor,
        "pool_purchase_minor": mandate.pool_purchase.amount_minor,
        "pool_contingency_minor": mandate.pool_contingency.amount_minor,
        "allowed_categories": list(mandate.allowed_categories),
        "recurring_purchase_allowed": mandate.recurring_purchase_allowed,
        "expires_after_minutes": mandate.expires_after_minutes,
    }
    return {
        "id": mandate.id,
        "status": mandate.status.value,
        "raw_prompt": mandate.objective,
        "compiled": compiled,
        "quality_target_bp": mandate.minimum_quality.value,
        "deadline_seconds": mandate.deadline_seconds,
        "budget_minor": mandate.budget.amount_minor,
        "currency": mandate.budget.currency,
    }


def to_domain(row: PersistenceRow) -> Mandate:
    """Rehydrate a mandate without leaking SQLAlchemy row types."""
    compiled = cast(Mapping[str, object], row["compiled"])
    currency = cast(str, row["currency"])
    return Mandate(
        id=MissionId(cast(UUID, row["id"])),
        objective=cast(str, compiled["objective"]),
        quantity=cast(int, compiled["quantity"]),
        minimum_quality=BasisPoints(cast(int, compiled["minimum_quality_bp"])),
        deadline_seconds=cast(int, row["deadline_seconds"]),
        budget=Money(cast(int, row["budget_minor"]), currency),
        pool_benchmark=Money(cast(int, compiled["pool_benchmark_minor"]), currency),
        pool_purchase=Money(cast(int, compiled["pool_purchase_minor"]), currency),
        pool_contingency=Money(cast(int, compiled["pool_contingency_minor"]), currency),
        allowed_categories=tuple(cast(list[str], compiled["allowed_categories"])),
        recurring_purchase_allowed=cast(bool, compiled["recurring_purchase_allowed"]),
        expires_after_minutes=cast(int, compiled["expires_after_minutes"]),
        status=MandateStatus(cast(str, row["status"])),
    )


__all__ = ["from_domain", "to_domain"]
