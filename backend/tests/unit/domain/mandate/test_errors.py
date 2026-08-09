"""Mandate errors form a typed hierarchy under DomainError."""

import pytest

from procuregraph.domain.mandate.errors import (
    InvalidMandateError,
    InvalidMandateTransitionError,
    MandateError,
    OverAllocationError,
)
from procuregraph.domain.shared.errors import DomainError


@pytest.mark.parametrize(
    "error",
    [
        InvalidMandateError(("objective: must be a non-empty string",)),
        OverAllocationError(2100, 2000),
        InvalidMandateTransitionError("draft", "completed"),
    ],
)
def test_every_mandate_error_is_a_domain_error(error: MandateError) -> None:
    assert isinstance(error, MandateError)
    assert isinstance(error, DomainError)


def test_errors_carry_machine_readable_context() -> None:
    assert InvalidMandateError(("p1",)).problems == ("p1",)
    over = OverAllocationError(2100, 2000)
    assert (over.allocated_minor, over.budget_minor) == (2100, 2000)
    transition = InvalidMandateTransitionError("draft", "completed")
    assert (transition.current, transition.target) == ("draft", "completed")
