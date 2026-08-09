from procuregraph.application.ports.records import PolicyEvaluation
from procuregraph.domain.policy.verdict import RuleResult, Severity, VerdictDecision
from procuregraph.infrastructure.db import policy_evaluation_converter
from tests.unit.infrastructure.db.conftest import proposal, uid


def test_policy_evaluation_round_trip_covers_pass_and_failure() -> None:
    source = PolicyEvaluation(
        id=uid(80),
        proposal_id=proposal().id,
        proposal_version=1,
        policy_version="v1",
        policy_hash="hash",
        input_digest="digest",
        verdict=VerdictDecision.BLOCK,
        block_class=Severity.SECURITY,
        reasons=("injection",),
        rule_results=(
            RuleResult.ok("budget"),
            RuleResult.fail("injection", Severity.SECURITY, "detected"),
        ),
    )
    assert (
        policy_evaluation_converter.to_domain(policy_evaluation_converter.from_domain(source))
        == source
    )


def test_allow_evaluation_has_no_block_class() -> None:
    source = PolicyEvaluation(
        id=uid(81),
        proposal_id=proposal().id,
        proposal_version=1,
        policy_version="v1",
        policy_hash="hash",
        input_digest="digest",
        verdict=VerdictDecision.ALLOW,
        block_class=None,
        reasons=(),
        rule_results=(RuleResult.ok("budget"),),
    )
    assert (
        policy_evaluation_converter.to_domain(policy_evaluation_converter.from_domain(source))
        == source
    )
