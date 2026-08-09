"""Budget errors form a typed hierarchy under DomainError."""

import pytest

from procuregraph.domain.budget.errors import (
    BudgetError,
    InsufficientFundsError,
    InvalidAccountError,
    InvalidJournalError,
    InvalidPostingError,
    InvalidTransferError,
    NonPositiveAmountError,
    UnbalancedJournalError,
)
from procuregraph.domain.shared.errors import DomainError


@pytest.mark.parametrize(
    "error",
    [
        NonPositiveAmountError(-1),
        InsufficientFundsError("purchase", 200, 100),
        InvalidAccountError("bad"),
        InvalidJournalError("bad"),
        UnbalancedJournalError(100, 99),
        InvalidPostingError("bad"),
        InvalidTransferError("bad"),
    ],
)
def test_every_budget_error_is_a_domain_error(error: BudgetError) -> None:
    assert isinstance(error, BudgetError)
    assert isinstance(error, DomainError)


def test_errors_carry_machine_readable_context() -> None:
    insufficient = InsufficientFundsError("purchase", 200, 100)
    assert (insufficient.pool_key, insufficient.requested_minor, insufficient.held_minor) == (
        "purchase",
        200,
        100,
    )
    assert NonPositiveAmountError(-1).amount_minor == -1
