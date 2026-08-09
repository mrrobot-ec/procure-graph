"""Payment errors form a typed hierarchy under DomainError."""

import pytest

from procuregraph.domain.payment.errors import (
    AttemptConflictError,
    InvalidCardScopeError,
    InvalidProposalError,
    InvalidTransitionError,
    PaymentError,
)
from procuregraph.domain.shared.errors import DomainError


@pytest.mark.parametrize(
    "error",
    [
        InvalidTransitionError("payment_proposal", "settled", "executing"),
        AttemptConflictError("p-1"),
        InvalidProposalError("bad"),
        InvalidCardScopeError("bad"),
    ],
)
def test_every_payment_error_is_a_domain_error(error: PaymentError) -> None:
    assert isinstance(error, PaymentError)
    assert isinstance(error, DomainError)


def test_errors_carry_machine_readable_context() -> None:
    transition_error = InvalidTransitionError("credential", "retired", "active")
    assert (transition_error.entity, transition_error.current, transition_error.target) == (
        "credential",
        "retired",
        "active",
    )
    assert AttemptConflictError("p-1").proposal_id == "p-1"
