"""WithinEnvelope: amount must fit the remaining pool and the effective spend grant."""

from __future__ import annotations

from typing import Final

from procuregraph.domain.policy.context import PolicyContext
from procuregraph.domain.policy.verdict import RuleResult, Severity

RULE: Final = "within_envelope"
OVER_ENVELOPE: Final = "over_envelope"


def evaluate(ctx: PolicyContext) -> RuleResult:
    over_pool = ctx.amount > ctx.remaining_pool
    over_task_cap = ctx.grant_per_task_cap is not None and ctx.amount > ctx.grant_per_task_cap
    over_total = ctx.grant_remaining_total is not None and ctx.amount > ctx.grant_remaining_total
    if over_pool or over_task_cap or over_total:
        return RuleResult.fail(RULE, Severity.SECURITY, OVER_ENVELOPE)
    return RuleResult.ok(RULE)
