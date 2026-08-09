"""Policy errors form a typed hierarchy under DomainError."""

import pytest

from procuregraph.domain.policy.errors import (
    InvalidRuleResultError,
    InvalidVerdictError,
    PolicyError,
)
from procuregraph.domain.shared.errors import DomainError


@pytest.mark.parametrize(
    "error",
    [InvalidRuleResultError("bad"), InvalidVerdictError("bad")],
)
def test_every_policy_error_is_a_domain_error(error: PolicyError) -> None:
    assert isinstance(error, PolicyError)
    assert isinstance(error, DomainError)
