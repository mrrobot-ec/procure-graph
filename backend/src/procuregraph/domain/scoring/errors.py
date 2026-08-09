"""Typed errors raised by the scoring package."""

from __future__ import annotations

from procuregraph.domain.shared.errors import DomainError


class ScoringError(DomainError):
    """Base class for every scoring-package error."""


class InvalidScoringPolicyError(ScoringError):
    """Raised when a scoring-policy version record is incomplete."""
