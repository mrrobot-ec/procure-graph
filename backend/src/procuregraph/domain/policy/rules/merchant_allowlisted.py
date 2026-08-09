"""MerchantAllowlisted: the proposal merchant must be the scorer-selected merchant."""

from __future__ import annotations

from typing import Final

from procuregraph.domain.policy.context import PolicyContext
from procuregraph.domain.policy.verdict import RuleResult, Severity

RULE: Final = "merchant_allowlisted"
MERCHANT_NOT_ALLOWED: Final = "merchant_not_allowed"


def evaluate(ctx: PolicyContext) -> RuleResult:
    if ctx.merchant_id != ctx.selected_merchant_id:
        return RuleResult.fail(RULE, Severity.SECURITY, MERCHANT_NOT_ALLOWED)
    return RuleResult.ok(RULE)
