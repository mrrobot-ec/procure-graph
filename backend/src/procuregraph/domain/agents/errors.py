"""Typed errors raised by the agent registry aggregate."""

from __future__ import annotations

from procuregraph.domain.shared.errors import DomainError


class AgentsError(DomainError):
    """Base class for every agents-package error."""


class InvalidAgentTransitionError(AgentsError):
    """Raised when an agent status change is not in the allowed-transitions table."""

    def __init__(self, current: str, target: str) -> None:
        super().__init__(f"agent cannot move from {current!r} to {target!r}")
        self.current = current
        self.target = target


class ActivationBlockedError(AgentsError):
    """Raised when activation is attempted without a gated prompt version."""


class AlreadyGatedError(AgentsError):
    """Raised when a prompt version's gate stamp would be overwritten."""


class InvalidPromptVersionError(AgentsError):
    """Raised when a prompt version record is structurally invalid."""


class InvalidGrantError(AgentsError):
    """Raised when a spend grant violates its scope or amount invariants."""


class AlreadyRevokedError(AgentsError):
    """Raised when a revoked grant is revoked again."""
