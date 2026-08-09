"""NoRecurring: recurring terms against the mandate's recurring policy."""

from procuregraph.domain.policy.rules.no_recurring import RECURRING_NOT_ALLOWED, evaluate
from procuregraph.domain.policy.verdict import Severity
from tests.unit.domain.policy.conftest import make_context


def test_non_recurring_terms_pass() -> None:
    assert evaluate(make_context()).passed


def test_recurring_terms_fail_when_the_mandate_forbids_them() -> None:
    result = evaluate(make_context(recurring_terms=True))
    assert result.reasons == (RECURRING_NOT_ALLOWED,)
    assert result.severity is Severity.SECURITY


def test_recurring_terms_pass_when_the_mandate_allows_them() -> None:
    assert evaluate(make_context(recurring_terms=True, recurring_allowed=True)).passed
