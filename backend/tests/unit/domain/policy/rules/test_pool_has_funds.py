"""PoolHasFunds: available-balance branches."""

from procuregraph.domain.policy.rules.pool_has_funds import (
    POOL_INSUFFICIENT_FUNDS,
    evaluate,
)
from procuregraph.domain.policy.verdict import Severity
from tests.unit.domain.policy.conftest import make_context, usd


def test_a_covered_amount_passes() -> None:
    assert evaluate(make_context()).passed


def test_an_amount_equal_to_the_balance_passes() -> None:
    assert evaluate(make_context(amount=usd(1800), available_balance=usd(1800))).passed


def test_an_uncovered_amount_fails() -> None:
    result = evaluate(make_context(amount=usd(1801), available_balance=usd(1800)))
    assert not result.passed
    assert result.reasons == (POOL_INSUFFICIENT_FUNDS,)
    assert result.severity is Severity.SECURITY
