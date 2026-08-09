"""Mandate compilation re-derives sums and validates every required field."""

import pytest

from procuregraph.domain.mandate.errors import (
    InvalidMandateError,
    InvalidMandateTransitionError,
    OverAllocationError,
)
from procuregraph.domain.mandate.mandate import Mandate, mandate_problems
from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.domain.shared.money import Money
from tests.unit.domain.mandate.conftest import MISSION, demo_payload


class TestCompileFrom:
    def test_the_locked_demo_payload_compiles(self) -> None:
        mandate = Mandate.compile_from(MISSION, demo_payload())
        assert mandate.id == MISSION
        assert mandate.status is MandateStatus.DRAFT
        assert mandate.objective == "process_support_ticket_batch"
        assert mandate.quantity == 1000
        assert mandate.minimum_quality.value == 9500
        assert mandate.deadline_seconds == 300
        assert mandate.budget == Money(2000, "USD")
        assert mandate.pool_benchmark == Money(100, "USD")
        assert mandate.pool_purchase == Money(1800, "USD")
        assert mandate.pool_contingency == Money(100, "USD")
        assert mandate.allowed_categories == ("ai_services", "data_processing", "software")
        assert mandate.recurring_purchase_allowed is False
        assert mandate.expires_after_minutes == 20

    def test_pool_sums_are_rederived_and_over_allocation_is_refused(self) -> None:
        with pytest.raises(OverAllocationError) as exc:
            Mandate.compile_from(MISSION, demo_payload(pool_purchase_minor=1900))
        assert exc.value.allocated_minor == 2100
        assert exc.value.budget_minor == 2000

    def test_pool_sums_below_budget_are_accepted(self) -> None:
        mandate = Mandate.compile_from(MISSION, demo_payload(pool_contingency_minor=0))
        assert mandate.pool_contingency == Money(0, "USD")

    def test_an_invalid_payload_raises_with_every_problem_listed(self) -> None:
        with pytest.raises(InvalidMandateError) as exc:
            Mandate.compile_from(MISSION, demo_payload(objective="", quantity=0))
        assert exc.value.problems == (
            "objective: must be a non-empty string",
            "quantity: must be an integer >= 1",
        )


class TestMandateProblems:
    def test_the_complete_payload_has_no_problems(self) -> None:
        assert mandate_problems(demo_payload()) == ()

    @pytest.mark.parametrize(
        "key",
        [
            "objective",
            "quantity",
            "minimum_quality_bp",
            "deadline_seconds",
            "total_budget_minor",
            "pool_benchmark_minor",
            "pool_purchase_minor",
            "pool_contingency_minor",
            "allowed_categories",
            "recurring_purchase_allowed",
            "expires_after_minutes",
        ],
    )
    def test_every_required_field_is_reported_when_missing(self, key: str) -> None:
        payload = demo_payload()
        del payload[key]
        problems = mandate_problems(payload)
        assert len(problems) == 1
        assert problems[0].startswith(f"{key}:")

    @pytest.mark.parametrize(
        ("key", "value"),
        [
            ("objective", 7),
            ("quantity", "many"),
            ("quantity", 0),
            ("quantity", True),
            ("minimum_quality_bp", -1),
            ("minimum_quality_bp", 10001),
            ("deadline_seconds", 0),
            ("total_budget_minor", 0),
            ("pool_benchmark_minor", -1),
            ("pool_purchase_minor", -1),
            ("pool_contingency_minor", -1),
            ("allowed_categories", []),
            ("allowed_categories", "ai_services"),
            ("allowed_categories", ["ai_services", ""]),
            ("allowed_categories", ["ai_services", 3]),
            ("recurring_purchase_allowed", "no"),
            ("expires_after_minutes", 0),
        ],
    )
    def test_invalid_values_are_reported(self, key: str, value: object) -> None:
        problems = mandate_problems(demo_payload(**{key: value}))
        assert len(problems) == 1
        assert problems[0].startswith(f"{key}:")

    def test_upper_bound_is_reported_distinctly(self) -> None:
        problems = mandate_problems(demo_payload(minimum_quality_bp=10001))
        assert problems == ("minimum_quality_bp: must be an integer <= 10000",)

    def test_a_tuple_of_categories_is_also_accepted(self) -> None:
        assert mandate_problems(demo_payload(allowed_categories=("software",))) == ()


class TestStatusIntents:
    def test_the_happy_lifecycle(self) -> None:
        mandate = Mandate.compile_from(MISSION, demo_payload())
        mandate.activate()
        assert mandate.status is MandateStatus.ACTIVE
        mandate.complete()
        assert mandate.status is MandateStatus.COMPLETED

    def test_freeze_and_fail(self) -> None:
        mandate = Mandate.compile_from(MISSION, demo_payload())
        mandate.activate()
        mandate.freeze()
        assert mandate.status is MandateStatus.FROZEN
        mandate.fail()
        assert mandate.status is MandateStatus.FAILED

    def test_intents_reject_illegal_moves(self) -> None:
        mandate = Mandate.compile_from(MISSION, demo_payload())
        with pytest.raises(InvalidMandateTransitionError):
            mandate.complete()
