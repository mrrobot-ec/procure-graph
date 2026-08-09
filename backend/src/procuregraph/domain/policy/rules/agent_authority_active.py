"""AgentAuthorityActive: a frozen agent or revoked effective grant cannot spend."""

from __future__ import annotations

from typing import Final

from procuregraph.domain.policy.context import PolicyContext
from procuregraph.domain.policy.verdict import RuleResult, Severity

RULE: Final = "agent_authority_active"
AGENT_AUTHORITY_INACTIVE: Final = "agent_authority_inactive"


def evaluate(ctx: PolicyContext) -> RuleResult:
    if ctx.agent_frozen or ctx.grant_revoked:
        return RuleResult.fail(RULE, Severity.SECURITY, AGENT_AUTHORITY_INACTIVE)
    return RuleResult.ok(RULE)
