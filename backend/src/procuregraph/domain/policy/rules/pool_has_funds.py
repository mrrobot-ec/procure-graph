"""PoolHasFunds: the locked available balance must cover the amount."""

from __future__ import annotations

from typing import Final

from procuregraph.domain.policy.context import PolicyContext
from procuregraph.domain.policy.verdict import RuleResult, Severity

RULE: Final = "pool_has_funds"
POOL_INSUFFICIENT_FUNDS: Final = "pool_insufficient_funds"


def evaluate(ctx: PolicyContext) -> RuleResult:
    if ctx.amount > ctx.available_balance:
        return RuleResult.fail(RULE, Severity.SECURITY, POOL_INSUFFICIENT_FUNDS)
    return RuleResult.ok(RULE)
