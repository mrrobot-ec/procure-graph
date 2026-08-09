"""RuleResult and Verdict shape invariants."""

import pytest

from procuregraph.domain.policy.errors import InvalidRuleResultError, InvalidVerdictError
from procuregraph.domain.policy.verdict import (
    RuleResult,
    Severity,
    Verdict,
    VerdictDecision,
)


class TestRuleResult:
    def test_a_pass_has_no_reasons_and_no_severity(self) -> None:
        result = RuleResult.ok("within_envelope")
        assert result.passed
        assert result.reasons == ()
        assert result.severity is None

    def test_a_fail_carries_reasons_and_severity(self) -> None:
        result = RuleResult.fail(
            "outside_mandate_scope",
            Severity.SECURITY,
            "outside_mandate_scope",
            "task_link_missing",
        )
        assert not result.passed
        assert result.reasons == ("outside_mandate_scope", "task_link_missing")
        assert result.severity is Severity.SECURITY

    def test_a_fail_without_reasons_is_rejected(self) -> None:
        with pytest.raises(InvalidRuleResultError):
            RuleResult.fail("within_envelope", Severity.SECURITY)

    def test_reasons_without_a_severity_are_rejected(self) -> None:
        with pytest.raises(InvalidRuleResultError):
            RuleResult(rule="within_envelope", severity=None, reasons=("over_envelope",))


class TestVerdict:
    def test_a_block_requires_a_block_class(self) -> None:
        with pytest.raises(InvalidVerdictError):
            Verdict(VerdictDecision.BLOCK, None, ("merchant_not_allowed",), ())

    @pytest.mark.parametrize("decision", [VerdictDecision.ALLOW, VerdictDecision.ESCALATE])
    def test_a_non_block_refuses_a_block_class(self, decision: VerdictDecision) -> None:
        with pytest.raises(InvalidVerdictError):
            Verdict(decision, Severity.SECURITY, (), ())

    def test_only_a_security_block_revokes_authority(self) -> None:
        security = Verdict(VerdictDecision.BLOCK, Severity.SECURITY, ("merchant_not_allowed",), ())
        validation = Verdict(
            VerdictDecision.BLOCK, Severity.VALIDATION, ("mandate_incomplete",), ()
        )
        allow = Verdict(VerdictDecision.ALLOW, None, (), ())
        assert security.revokes_authority
        assert not validation.revokes_authority
        assert not allow.revokes_authority

    def test_vocabulary_is_lowercase_mirroring_the_db_check(self) -> None:
        assert [d.value for d in VerdictDecision] == ["allow", "block", "escalate"]
        assert [s.value for s in Severity] == ["validation", "security"]
