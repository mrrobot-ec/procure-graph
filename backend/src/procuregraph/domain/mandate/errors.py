"""Typed errors raised by the mandate aggregate."""

from __future__ import annotations

from procuregraph.domain.shared.errors import DomainError


class MandateError(DomainError):
    """Base class for every mandate-package error."""


class InvalidMandateError(MandateError):
    """Raised when a compiled mandate payload has missing or invalid required fields."""

    def __init__(self, problems: tuple[str, ...]) -> None:
        super().__init__(f"mandate payload is invalid: {', '.join(problems)}")
        self.problems = problems


class OverAllocationError(MandateError):
    """Raised when re-derived pool sums exceed the mandate's budget ceiling."""

    def __init__(self, allocated_minor: int, budget_minor: int) -> None:
        super().__init__(
            f"pool allocations {allocated_minor} exceed the mandate budget {budget_minor}"
        )
        self.allocated_minor = allocated_minor
        self.budget_minor = budget_minor


class InvalidMandateTransitionError(MandateError):
    """Raised when a mandate status change is not in the allowed-transitions table."""

    def __init__(self, current: str, target: str) -> None:
        super().__init__(f"mandate cannot move from {current!r} to {target!r}")
        self.current = current
        self.target = target
