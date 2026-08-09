"""Typed errors raised by the payment aggregate and its state machines."""

from __future__ import annotations

from procuregraph.domain.shared.errors import DomainError


class PaymentError(DomainError):
    """Base class for every payment-package error."""


class InvalidTransitionError(PaymentError):
    """Raised when a proposal/attempt/credential state change is not in its table."""

    def __init__(self, entity: str, current: str, target: str) -> None:
        super().__init__(f"{entity} cannot move from {current!r} to {target!r}")
        self.entity = entity
        self.current = current
        self.target = target


class AttemptConflictError(PaymentError):
    """Raised when a second live attempt would exist for one proposal."""

    def __init__(self, proposal_id: str) -> None:
        super().__init__(f"proposal {proposal_id} already has a live attempt")
        self.proposal_id = proposal_id


class InvalidProposalError(PaymentError):
    """Raised when a proposal is constructed with an invalid amount."""


class InvalidCardScopeError(PaymentError):
    """Raised when a card scope violates the credential-minimization defaults."""
