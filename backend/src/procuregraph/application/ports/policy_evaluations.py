"""Append-only policy evaluation persistence record."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from procuregraph.domain.policy.verdict import RuleResult, Severity, VerdictDecision
from procuregraph.domain.shared.ids import PaymentId


@dataclass(frozen=True)
class PolicyEvaluation:
    id: UUID
    proposal_id: PaymentId
    proposal_version: int
    policy_version: str
    policy_hash: str
    input_digest: str
    verdict: VerdictDecision
    block_class: Severity | None
    reasons: tuple[str, ...]
    rule_results: tuple[RuleResult, ...]
