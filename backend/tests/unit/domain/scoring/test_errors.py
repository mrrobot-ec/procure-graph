"""Scoring errors form a typed hierarchy under DomainError."""

from procuregraph.domain.scoring.errors import InvalidScoringPolicyError, ScoringError
from procuregraph.domain.shared.errors import DomainError


def test_every_scoring_error_is_a_domain_error() -> None:
    error = InvalidScoringPolicyError("bad")
    assert isinstance(error, ScoringError)
    assert isinstance(error, DomainError)
