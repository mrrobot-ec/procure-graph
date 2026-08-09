"""MandateComplete: missing/contradictory mandate fields are a validation fail (no freeze)."""

from __future__ import annotations

from typing import Final

from procuregraph.domain.policy.context import PolicyContext
from procuregraph.domain.policy.verdict import RuleResult, Severity

RULE: Final = "mandate_complete"
MANDATE_INCOMPLETE: Final = "mandate_incomplete"


def evaluate(ctx: PolicyContext) -> RuleResult:
    if ctx.mandate_problems:
        return RuleResult.fail(RULE, Severity.VALIDATION, MANDATE_INCOMPLETE)
    return RuleResult.ok(RULE)
