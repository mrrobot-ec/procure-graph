"""CardScope enforces the credential-minimization defaults at construction."""

import pytest

from procuregraph.domain.payment.card_scope import CardScope
from procuregraph.domain.payment.errors import InvalidCardScopeError
from procuregraph.domain.shared.money import Money


def scope(**overrides: object) -> CardScope:
    fields: dict[str, object] = {
        "merchant_lock": "legacybatch",
        "limit": Money(1200, "USD"),
        "expires_after_minutes": 20,
    }
    fields.update(overrides)
    return CardScope(**fields)  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional


def test_the_demo_scope_single_use_no_recurring_by_default() -> None:
    demo = scope()
    assert demo.merchant_lock == "legacybatch"
    assert demo.limit == Money(1200, "USD")
    assert demo.expires_after_minutes == 20
    assert demo.single_use is True
    assert demo.recurring_allowed is False


def test_a_missing_merchant_lock_is_rejected() -> None:
    with pytest.raises(InvalidCardScopeError):
        scope(merchant_lock="")


@pytest.mark.parametrize("limit_minor", [0, -1])
def test_a_non_positive_limit_is_rejected(limit_minor: int) -> None:
    with pytest.raises(InvalidCardScopeError):
        scope(limit=Money(limit_minor, "USD"))


@pytest.mark.parametrize("minutes", [0, -10])
def test_a_non_positive_expiry_is_rejected(minutes: int) -> None:
    with pytest.raises(InvalidCardScopeError):
        scope(expires_after_minutes=minutes)
