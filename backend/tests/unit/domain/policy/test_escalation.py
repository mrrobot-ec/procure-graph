"""Engine-level escalation triggers, tested separately from the rules (review B21)."""

from procuregraph.domain.policy.escalation import (
    ABOVE_SOFT_THRESHOLD,
    FLAGS_PRESENT,
    HUMAN_APPROVAL_REQUIRED,
    escalation_triggers,
)
from tests.unit.domain.policy.conftest import make_context, usd


def test_a_clean_context_triggers_nothing() -> None:
    assert escalation_triggers(make_context()) == ()


def test_nonzero_flags_on_money_adjacent_output_trigger() -> None:
    ctx = make_context(flags=("injection_suspected",))
    assert escalation_triggers(ctx) == (FLAGS_PRESENT,)


def test_amount_above_the_soft_threshold_triggers() -> None:
    ctx = make_context(soft_approval_threshold=usd(1000))
    assert escalation_triggers(ctx) == (ABOVE_SOFT_THRESHOLD,)


def test_amount_at_the_soft_threshold_does_not_trigger() -> None:
    ctx = make_context(soft_approval_threshold=usd(1200))
    assert escalation_triggers(ctx) == ()


def test_a_human_approval_category_triggers() -> None:
    ctx = make_context(human_approval_required=True)
    assert escalation_triggers(ctx) == (HUMAN_APPROVAL_REQUIRED,)


def test_triggers_stack_in_a_stable_order() -> None:
    ctx = make_context(
        flags=("injection_suspected",),
        soft_approval_threshold=usd(1000),
        human_approval_required=True,
    )
    assert escalation_triggers(ctx) == (
        FLAGS_PRESENT,
        ABOVE_SOFT_THRESHOLD,
        HUMAN_APPROVAL_REQUIRED,
    )
