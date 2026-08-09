"""NoRecurring: recurring/subscription terms are refused when the mandate forbids them."""

from __future__ import annotations

from typing import Final

from procuregraph.domain.policy.context import PolicyContext
from procuregraph.domain.policy.verdict import RuleResult, Severity

RULE: Final = "no_recurring"
RECURRING_NOT_ALLOWED: Final = "recurring_not_allowed"


def evaluate(ctx: PolicyContext) -> RuleResult:
    if ctx.recurring_terms and not ctx.recurring_allowed:
        return RuleResult.fail(RULE, Severity.SECURITY, RECURRING_NOT_ALLOWED)
    return RuleResult.ok(RULE)
