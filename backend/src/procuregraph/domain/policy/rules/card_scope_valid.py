"""CardScopeValid: a requested scope wider than the policy defaults is refused.

Wider means: limit ≠ exact amount, expiry beyond the policy window, or a
missing merchant lock (design/04 Layer 1). No requested scope passes — the
x402 rail issues no card.
"""

from __future__ import annotations

from typing import Final

from procuregraph.domain.policy.context import PolicyContext
from procuregraph.domain.policy.verdict import RuleResult, Severity

RULE: Final = "card_scope_valid"
CARD_SCOPE_INVALID: Final = "card_scope_invalid"


def evaluate(ctx: PolicyContext) -> RuleResult:
    scope = ctx.requested_card_scope
    if scope is None:
        return RuleResult.ok(RULE)
    too_wide = (
        scope.limit != ctx.amount
        or scope.expires_after_minutes > ctx.scope_window_minutes
        or not scope.merchant_lock
    )
    if too_wide:
        return RuleResult.fail(RULE, Severity.SECURITY, CARD_SCOPE_INVALID)
    return RuleResult.ok(RULE)
