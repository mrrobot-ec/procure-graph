"""MerchantAllowlisted: every reachable branch."""

from procuregraph.domain.policy.rules.merchant_allowlisted import (
    MERCHANT_NOT_ALLOWED,
    RULE,
    evaluate,
)
from procuregraph.domain.policy.verdict import Severity
from tests.unit.domain.policy.conftest import make_context


def test_the_scorer_selected_merchant_passes() -> None:
    assert evaluate(make_context()).passed


def test_any_other_merchant_fails_with_merchant_not_allowed() -> None:
    result = evaluate(make_context(merchant_id="giftcardhub"))
    assert not result.passed
    assert result.rule == RULE
    assert result.reasons == (MERCHANT_NOT_ALLOWED,)
    assert result.severity is Severity.SECURITY
