"""Mandate aggregate root: the compiled, validated outcome contract of a mission.

The LLM transcribes the mandate; this module validates every field and re-derives
pool sums — the model's arithmetic is never trusted (product spec §3).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import cast

from procuregraph.domain.mandate.errors import InvalidMandateError, OverAllocationError
from procuregraph.domain.mandate.status import MandateStatus, require_mandate_transition
from procuregraph.domain.shared.ids import MissionId
from procuregraph.domain.shared.money import USD, Money
from procuregraph.domain.shared.quality import MAX_BASIS_POINTS, BasisPoints


@dataclass
class Mandate:
    """Aggregate root over the mission's compiled outcome contract.

    Invariant: pool allocations never exceed the immutable budget ceiling, and
    status only moves along the MANDATE_TRANSITIONS table.
    """

    id: MissionId
    objective: str
    quantity: int
    minimum_quality: BasisPoints
    deadline_seconds: int
    budget: Money
    pool_benchmark: Money
    pool_purchase: Money
    pool_contingency: Money
    allowed_categories: tuple[str, ...]
    recurring_purchase_allowed: bool
    expires_after_minutes: int
    status: MandateStatus = field(default=MandateStatus.DRAFT)

    @classmethod
    def compile_from(cls, mission_id: MissionId, payload: Mapping[str, object]) -> Mandate:
        """Validate a transcribed payload and re-derive its pool sums."""
        problems = mandate_problems(payload)
        if problems:
            raise InvalidMandateError(problems)
        budget_minor = cast(int, payload["total_budget_minor"])
        pools_minor = (
            cast(int, payload["pool_benchmark_minor"]),
            cast(int, payload["pool_purchase_minor"]),
            cast(int, payload["pool_contingency_minor"]),
        )
        if sum(pools_minor) > budget_minor:
            raise OverAllocationError(sum(pools_minor), budget_minor)
        return cls(
            id=mission_id,
            objective=cast(str, payload["objective"]),
            quantity=cast(int, payload["quantity"]),
            minimum_quality=BasisPoints(cast(int, payload["minimum_quality_bp"])),
            deadline_seconds=cast(int, payload["deadline_seconds"]),
            budget=Money(budget_minor, USD),
            pool_benchmark=Money(pools_minor[0], USD),
            pool_purchase=Money(pools_minor[1], USD),
            pool_contingency=Money(pools_minor[2], USD),
            allowed_categories=tuple(cast("Sequence[str]", payload["allowed_categories"])),
            recurring_purchase_allowed=cast(bool, payload["recurring_purchase_allowed"]),
            expires_after_minutes=cast(int, payload["expires_after_minutes"]),
        )

    def activate(self) -> None:
        self.status = require_mandate_transition(self.status, MandateStatus.ACTIVE)

    def complete(self) -> None:
        self.status = require_mandate_transition(self.status, MandateStatus.COMPLETED)

    def freeze(self) -> None:
        self.status = require_mandate_transition(self.status, MandateStatus.FROZEN)

    def fail(self) -> None:
        self.status = require_mandate_transition(self.status, MandateStatus.FAILED)


def mandate_problems(payload: Mapping[str, object]) -> tuple[str, ...]:
    """Return every missing/invalid required field, in field order; empty means complete."""
    checks = (
        _non_empty_str(payload, "objective"),
        _bounded_int(payload, "quantity", minimum=1),
        _bounded_int(payload, "minimum_quality_bp", minimum=0, maximum=MAX_BASIS_POINTS),
        _bounded_int(payload, "deadline_seconds", minimum=1),
        _bounded_int(payload, "total_budget_minor", minimum=1),
        _bounded_int(payload, "pool_benchmark_minor", minimum=0),
        _bounded_int(payload, "pool_purchase_minor", minimum=0),
        _bounded_int(payload, "pool_contingency_minor", minimum=0),
        _category_list(payload, "allowed_categories"),
        _strict_bool(payload, "recurring_purchase_allowed"),
        _bounded_int(payload, "expires_after_minutes", minimum=1),
    )
    return tuple(problem for problem in checks if problem is not None)


def _non_empty_str(payload: Mapping[str, object], key: str) -> str | None:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        return f"{key}: must be a non-empty string"
    return None


def _bounded_int(
    payload: Mapping[str, object],
    key: str,
    minimum: int,
    maximum: int | None = None,
) -> str | None:
    value = payload.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        return f"{key}: must be an integer >= {minimum}"
    if maximum is not None and value > maximum:
        return f"{key}: must be an integer <= {maximum}"
    return None


def _category_list(payload: Mapping[str, object], key: str) -> str | None:
    value = payload.get(key)
    if not isinstance(value, list | tuple) or not value:
        return f"{key}: must be a non-empty list of category strings"
    if any(not isinstance(item, str) or not item for item in value):
        return f"{key}: must be a non-empty list of category strings"
    return None


def _strict_bool(payload: Mapping[str, object], key: str) -> str | None:
    if not isinstance(payload.get(key), bool):
        return f"{key}: must be a boolean"
    return None
