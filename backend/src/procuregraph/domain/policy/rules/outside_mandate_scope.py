"""OutsideMandateScope: category and scorer-selected-provider scope, deterministically.

A purchase outside the mandate's categories, or not for the scorer-selected
provider, is out of scope (design/04); task linkage is task_linked's rule.
"""

from __future__ import annotations

from typing import Final

from procuregraph.domain.policy.context import PolicyContext
from procuregraph.domain.policy.verdict import RuleResult, Severity

RULE: Final = "outside_mandate_scope"
OUTSIDE_MANDATE_SCOPE: Final = "outside_mandate_scope"


def evaluate(ctx: PolicyContext) -> RuleResult:
    if (
        ctx.provider_category not in ctx.allowed_categories
        or ctx.provider_id != ctx.selected_provider_id
    ):
        return RuleResult.fail(RULE, Severity.SECURITY, OUTSIDE_MANDATE_SCOPE)
    return RuleResult.ok(RULE)
