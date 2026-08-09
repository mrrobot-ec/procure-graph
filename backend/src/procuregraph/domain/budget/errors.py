"""Typed errors raised by the budget aggregate and its journal invariants."""

from __future__ import annotations

from procuregraph.domain.shared.errors import DomainError


class BudgetError(DomainError):
    """Base class for every budget-package error."""


class NonPositiveAmountError(BudgetError):
    """Raised when a money movement is requested with a zero or negative amount."""

    def __init__(self, amount_minor: int) -> None:
        super().__init__(f"money movements require a positive amount, got {amount_minor}")
        self.amount_minor = amount_minor


class InsufficientFundsError(BudgetError):
    """Raised when a pool balance cannot cover a requested movement."""

    def __init__(self, pool_key: str, requested_minor: int, held_minor: int) -> None:
        super().__init__(
            f"pool {pool_key!r} holds {held_minor} minor units, cannot move {requested_minor}"
        )
        self.pool_key = pool_key
        self.requested_minor = requested_minor
        self.held_minor = held_minor


class InvalidAccountError(BudgetError):
    """Raised when an account row violates its kind/pool/mission wiring."""


class InvalidJournalError(BudgetError):
    """Raised when a journal entry violates a structural invariant (lines, key, linkage)."""


class UnbalancedJournalError(BudgetError):
    """Raised when a journal entry's debit and credit totals differ."""

    def __init__(self, debit_total_minor: int, credit_total_minor: int) -> None:
        super().__init__(
            f"journal legs must balance: debits {debit_total_minor} != credits {credit_total_minor}"
        )
        self.debit_total_minor = debit_total_minor
        self.credit_total_minor = credit_total_minor


class InvalidPostingError(BudgetError):
    """Raised when a journal leg violates the posting matrix for its reason."""


class InvalidTransferError(BudgetError):
    """Raised when a cross-pool transfer targets the same pool or another mission."""
