"""OutsideMandateScope: category and scorer-selected-provider scope, deterministically."""

from procuregraph.domain.policy.rules.outside_mandate_scope import (
    OUTSIDE_MANDATE_SCOPE,
    evaluate,
)
from procuregraph.domain.policy.verdict import Severity
from tests.unit.domain.policy.conftest import make_context


def test_an_in_scope_purchase_passes() -> None:
    assert evaluate(make_context()).passed


def test_a_category_outside_the_mandate_is_out_of_scope() -> None:
    result = evaluate(make_context(provider_category="gift_cards"))
    assert result.reasons == (OUTSIDE_MANDATE_SCOPE,)
    assert result.severity is Severity.SECURITY


def test_a_provider_other_than_the_scorer_selected_one_is_out_of_scope() -> None:
    result = evaluate(make_context(provider_id="giftcardhub"))
    assert result.reasons == (OUTSIDE_MANDATE_SCOPE,)


def test_a_missing_task_link_alone_is_not_a_scope_failure() -> None:
    assert evaluate(make_context(proposal_task_id=None)).passed
