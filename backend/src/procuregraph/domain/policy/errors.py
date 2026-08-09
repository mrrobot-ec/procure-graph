"""Typed errors raised by the policy package."""

from __future__ import annotations

from procuregraph.domain.shared.errors import DomainError


class PolicyError(DomainError):
    """Base class for every policy-package error."""


class InvalidRuleResultError(PolicyError):
    """Raised when a rule result mixes pass and fail shapes."""


class InvalidVerdictError(PolicyError):
    """Raised when a verdict's decision and block class are inconsistent."""
