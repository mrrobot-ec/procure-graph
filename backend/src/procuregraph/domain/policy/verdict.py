"""Verdict, RuleResult, and Severity: the machine-readable rule-result algebra.

Each rule returns pass or fail(reasons, severity); severity ∈ {validation,
security}. Rules never escalate individually — the engine does (design/04).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from procuregraph.domain.policy.errors import InvalidRuleResultError, InvalidVerdictError


class Severity(StrEnum):
    VALIDATION = "validation"
    SECURITY = "security"


class VerdictDecision(StrEnum):
    ALLOW = "allow"
    BLOCK = "block"
    ESCALATE = "escalate"


@dataclass(frozen=True)
class RuleResult:
    """One rule's outcome: pass (no reasons) or fail (reasons + severity)."""

    rule: str
    severity: Severity | None
    reasons: tuple[str, ...]

    def __post_init__(self) -> None:
        if (self.severity is None) != (len(self.reasons) == 0):
            raise InvalidRuleResultError(
                f"rule {self.rule!r} must fail with reasons and a severity, or pass with neither"
            )

    @classmethod
    def ok(cls, rule: str) -> RuleResult:
        return cls(rule=rule, severity=None, reasons=())

    @classmethod
    def fail(cls, rule: str, severity: Severity, *reasons: str) -> RuleResult:
        return cls(rule=rule, severity=severity, reasons=reasons)

    @property
    def passed(self) -> bool:
        return self.severity is None


@dataclass(frozen=True)
class Verdict:
    """The engine's combined decision with machine-readable stacked reasons."""

    decision: VerdictDecision
    block_class: Severity | None
    reasons: tuple[str, ...]
    rule_results: tuple[RuleResult, ...]

    def __post_init__(self) -> None:
        if (self.decision is VerdictDecision.BLOCK) != (self.block_class is not None):
            raise InvalidVerdictError(
                f"decision {self.decision} and block class {self.block_class} are inconsistent"
            )

    @property
    def revokes_authority(self) -> bool:
        """Only a security block freezes the mission-scoped grant; validation never does."""
        return self.block_class is Severity.SECURITY
