"""MandateComplete: the only validation-severity rule."""

from procuregraph.domain.policy.rules.mandate_complete import MANDATE_INCOMPLETE, evaluate
from procuregraph.domain.policy.verdict import Severity
from tests.unit.domain.policy.conftest import make_context


def test_a_complete_mandate_passes() -> None:
    assert evaluate(make_context()).passed


def test_reported_problems_fail_with_validation_severity() -> None:
    result = evaluate(make_context(mandate_problems=("objective: must be a non-empty string",)))
    assert not result.passed
    assert result.reasons == (MANDATE_INCOMPLETE,)
    assert result.severity is Severity.VALIDATION
