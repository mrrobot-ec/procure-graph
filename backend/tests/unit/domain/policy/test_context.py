"""PolicyContext is a frozen record of decision-time facts."""

import dataclasses

import pytest

from procuregraph.domain.policy.context import RequestedCardScope
from tests.unit.domain.policy.conftest import make_context, usd


def test_the_context_is_immutable() -> None:
    ctx = make_context()
    with pytest.raises(dataclasses.FrozenInstanceError):
        ctx.amount = usd(1)  # type: ignore[misc]  # mutation intentionally verifies frozen-state rejection


def test_the_requested_scope_is_plain_facts() -> None:
    scope = RequestedCardScope(limit=usd(1200), expires_after_minutes=20, merchant_lock=None)
    assert scope.merchant_lock is None
    assert scope.limit == usd(1200)
