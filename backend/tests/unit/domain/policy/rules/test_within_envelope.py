"""WithinEnvelope: pool remaining, per-task cap, and grant-total branches."""

import pytest

from procuregraph.domain.policy.context import PolicyContext
from procuregraph.domain.policy.rules.within_envelope import OVER_ENVELOPE, evaluate
from procuregraph.domain.policy.verdict import Severity
from tests.unit.domain.policy.conftest import make_context, usd


def test_an_amount_within_every_envelope_passes() -> None:
    assert evaluate(make_context()).passed


def test_an_amount_at_the_exact_boundary_passes() -> None:
    ctx = make_context(
        amount=usd(1800),
        remaining_pool=usd(1800),
        grant_per_task_cap=usd(1800),
        grant_remaining_total=usd(1800),
    )
    assert evaluate(ctx).passed


@pytest.mark.parametrize(
    "ctx",
    [
        make_context(amount=usd(1801), remaining_pool=usd(1800)),
        make_context(amount=usd(1801), grant_per_task_cap=usd(1800)),
        make_context(amount=usd(1801), grant_remaining_total=usd(1800)),
    ],
    ids=["over_pool", "over_per_task_cap", "over_grant_total"],
)
def test_exceeding_any_envelope_fails_with_over_envelope(ctx: PolicyContext) -> None:
    result = evaluate(ctx)
    assert not result.passed
    assert result.reasons == (OVER_ENVELOPE,)
    assert result.severity is Severity.SECURITY


def test_absent_grant_caps_do_not_constrain() -> None:
    ctx = make_context(grant_per_task_cap=None, grant_remaining_total=None)
    assert evaluate(ctx).passed
