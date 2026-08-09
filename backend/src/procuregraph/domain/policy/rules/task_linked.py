"""TaskLinked: the purchase must be anchored to the scorer-selected purchase task.

A proposal with no task link — or linked to a different task — is unanchored
spending (design/04), regardless of budget or merchant standing.
"""

from __future__ import annotations

from typing import Final

from procuregraph.domain.policy.context import PolicyContext
from procuregraph.domain.policy.verdict import RuleResult, Severity

RULE: Final = "task_linked"
TASK_LINK_MISSING: Final = "task_link_missing"


def evaluate(ctx: PolicyContext) -> RuleResult:
    if (
        ctx.proposal_task_id is None
        or ctx.purchase_task_id is None
        or ctx.proposal_task_id != ctx.purchase_task_id
    ):
        return RuleResult.fail(RULE, Severity.SECURITY, TASK_LINK_MISSING)
    return RuleResult.ok(RULE)
