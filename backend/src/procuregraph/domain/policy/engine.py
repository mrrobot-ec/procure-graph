"""PolicyEngine: AND-combines registered rules into one Verdict (no rule logic here).

Mapping (design/04 Layer 1): any security fail → security BLOCK; only-validation
fails → validation reject (no freeze); explicit triggers → ESCALATE; else ALLOW.
New rules are new files in rules/ registered in the composition root — this
engine body does not change when the catalog grows.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from procuregraph.domain.policy.context import PolicyContext
from procuregraph.domain.policy.escalation import escalation_triggers
from procuregraph.domain.policy.verdict import RuleResult, Severity, Verdict, VerdictDecision

PolicyRule = Callable[[PolicyContext], RuleResult]


@dataclass(frozen=True)
class PolicyEngine:
    """Combines rule results into ALLOW / BLOCK / ESCALATE with stacked reasons."""

    rules: tuple[PolicyRule, ...]

    def evaluate(self, ctx: PolicyContext) -> Verdict:
        results = tuple(rule(ctx) for rule in self.rules)
        failed = tuple(result for result in results if not result.passed)
        reasons = tuple(reason for result in failed for reason in result.reasons)
        if any(result.severity is Severity.SECURITY for result in failed):
            return Verdict(VerdictDecision.BLOCK, Severity.SECURITY, reasons, results)
        if failed:
            return Verdict(VerdictDecision.BLOCK, Severity.VALIDATION, reasons, results)
        triggers = escalation_triggers(ctx)
        if triggers:
            return Verdict(VerdictDecision.ESCALATE, None, triggers, results)
        return Verdict(VerdictDecision.ALLOW, None, (), results)
