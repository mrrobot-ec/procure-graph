"""Anti-corruption conversion for append-only policy evaluations."""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast
from uuid import UUID

from procuregraph.application.ports.records import PolicyEvaluation
from procuregraph.domain.policy.verdict import RuleResult, Severity, VerdictDecision
from procuregraph.domain.shared.ids import PaymentId
from procuregraph.infrastructure.db.row_types import PersistenceRow


def from_domain(evaluation: PolicyEvaluation) -> dict[str, object]:
    results = [
        {
            "rule": result.rule,
            "severity": result.severity.value if result.severity is not None else None,
            "reasons": list(result.reasons),
        }
        for result in evaluation.rule_results
    ]
    return {
        "id": evaluation.id,
        "proposal_id": evaluation.proposal_id,
        "proposal_version": evaluation.proposal_version,
        "policy_version": evaluation.policy_version,
        "policy_hash": evaluation.policy_hash,
        "input_digest": evaluation.input_digest,
        "verdict": evaluation.verdict.value,
        "block_class": (
            evaluation.block_class.value if evaluation.block_class is not None else None
        ),
        "rule_results": {"reasons": list(evaluation.reasons), "results": results},
    }


def to_domain(row: PersistenceRow) -> PolicyEvaluation:
    payload = cast(Mapping[str, object], row["rule_results"])
    results = cast(list[Mapping[str, object]], payload["results"])
    block_class = cast(str | None, row["block_class"])
    return PolicyEvaluation(
        id=cast(UUID, row["id"]),
        proposal_id=PaymentId(cast(UUID, row["proposal_id"])),
        proposal_version=cast(int, row["proposal_version"]),
        policy_version=cast(str, row["policy_version"]),
        policy_hash=cast(str, row["policy_hash"]),
        input_digest=cast(str, row["input_digest"]),
        verdict=VerdictDecision(cast(str, row["verdict"])),
        block_class=Severity(block_class) if block_class is not None else None,
        reasons=tuple(cast(list[str], payload["reasons"])),
        rule_results=tuple(_rule_result(item) for item in results),
    )


def _rule_result(row: Mapping[str, object]) -> RuleResult:
    severity = cast(str | None, row["severity"])
    return RuleResult(
        rule=cast(str, row["rule"]),
        severity=Severity(severity) if severity is not None else None,
        reasons=tuple(cast(list[str], row["reasons"])),
    )


__all__ = ["from_domain", "to_domain"]
