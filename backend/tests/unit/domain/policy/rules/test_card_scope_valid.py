"""CardScopeValid: every way a requested scope can be wider than policy defaults."""

import pytest

from procuregraph.domain.policy.context import RequestedCardScope
from procuregraph.domain.policy.rules.card_scope_valid import CARD_SCOPE_INVALID, evaluate
from procuregraph.domain.policy.verdict import Severity
from tests.unit.domain.policy.conftest import make_context, usd


def test_the_default_tight_scope_passes() -> None:
    assert evaluate(make_context()).passed


def test_no_requested_scope_passes_x402_issues_no_card() -> None:
    assert evaluate(make_context(requested_card_scope=None)).passed


@pytest.mark.parametrize(
    "scope",
    [
        RequestedCardScope(limit=usd(1500), expires_after_minutes=20, merchant_lock="legacybatch"),
        RequestedCardScope(limit=usd(1200), expires_after_minutes=21, merchant_lock="legacybatch"),
        RequestedCardScope(limit=usd(1200), expires_after_minutes=20, merchant_lock=None),
        RequestedCardScope(limit=usd(1200), expires_after_minutes=20, merchant_lock=""),
    ],
    ids=["limit_not_exact", "expiry_beyond_window", "no_merchant_lock", "empty_merchant_lock"],
)
def test_a_wider_scope_fails(scope: RequestedCardScope) -> None:
    result = evaluate(make_context(requested_card_scope=scope))
    assert not result.passed
    assert result.reasons == (CARD_SCOPE_INVALID,)
    assert result.severity is Severity.SECURITY
