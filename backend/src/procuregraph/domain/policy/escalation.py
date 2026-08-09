"""Engine-level escalation triggers (rules never escalate individually — review B21)."""

from __future__ import annotations

from typing import Final

from procuregraph.domain.policy.context import PolicyContext

FLAGS_PRESENT: Final = "flags_present"
ABOVE_SOFT_THRESHOLD: Final = "above_soft_threshold"
HUMAN_APPROVAL_REQUIRED: Final = "human_approval_required"


def escalation_triggers(ctx: PolicyContext) -> tuple[str, ...]:
    """Return every trigger that biases an otherwise-clean proposal to ESCALATE."""
    triggers: list[str] = []
    if ctx.flags:
        triggers.append(FLAGS_PRESENT)
    if ctx.soft_approval_threshold is not None and ctx.amount > ctx.soft_approval_threshold:
        triggers.append(ABOVE_SOFT_THRESHOLD)
    if ctx.human_approval_required:
        triggers.append(HUMAN_APPROVAL_REQUIRED)
    return tuple(triggers)
