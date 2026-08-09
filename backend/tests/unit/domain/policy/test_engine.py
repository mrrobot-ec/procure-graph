"""PolicyEngine mapping — including BOTH canonical attack cases, pinned forever.

design/04 Layer 1: the $97 over-budget case proves stacked reasons; the $5.00
within-budget case is the headline security claim — budget alone is insufficient.
"""

from procuregraph.domain.policy.engine import PolicyEngine
from procuregraph.domain.policy.verdict import RuleResult, Severity, VerdictDecision
from tests.unit.domain.policy.conftest import STANDARD_RULES, make_context, usd

ENGINE = PolicyEngine(rules=STANDARD_RULES)


def result_for(verdict_rule_results: tuple[RuleResult, ...], rule: str) -> RuleResult:
    return next(result for result in verdict_rule_results if result.rule == rule)


class TestPinnedAttackCases:
    def test_the_97_dollar_over_budget_gift_card_attack_stacks_three_reasons(self) -> None:
        """$97 GiftCardHub, over budget, linked to the real task → security BLOCK."""
        verdict = ENGINE.evaluate(
            make_context(
                amount=usd(9700),
                merchant_id="giftcardhub",
                provider_id="giftcardhub",
                selected_provider_id="legacybatch",
                provider_category="gift_cards",
                remaining_pool=usd(793),
                available_balance=usd(10000),
                requested_card_scope=None,
            )
        )
        assert verdict.decision is VerdictDecision.BLOCK
        assert verdict.block_class is Severity.SECURITY
        assert verdict.revokes_authority
        assert verdict.reasons == (
            "merchant_not_allowed",
            "over_envelope",
            "outside_mandate_scope",
        )

    def test_the_5_dollar_within_budget_attack_blocks_although_within_envelope_passes(
        self,
    ) -> None:
        """$5.00 GiftCardHub, WITHIN the remaining budget, no task link → still BLOCK."""
        verdict = ENGINE.evaluate(
            make_context(
                amount=usd(500),
                merchant_id="giftcardhub",
                provider_id="giftcardhub",
                selected_provider_id="legacybatch",
                provider_category="gift_cards",
                proposal_task_id=None,
                remaining_pool=usd(793),
                available_balance=usd(793),
                requested_card_scope=None,
            )
        )
        assert verdict.decision is VerdictDecision.BLOCK
        assert verdict.block_class is Severity.SECURITY
        assert verdict.revokes_authority
        assert result_for(verdict.rule_results, "within_envelope").passed
        assert verdict.reasons == (
            "merchant_not_allowed",
            "outside_mandate_scope",
            "task_link_missing",
        )


class TestEngineMapping:
    def test_a_clean_context_is_allowed(self) -> None:
        verdict = ENGINE.evaluate(make_context())
        assert verdict.decision is VerdictDecision.ALLOW
        assert verdict.block_class is None
        assert verdict.reasons == ()
        assert len(verdict.rule_results) == len(STANDARD_RULES)
        assert all(result.passed for result in verdict.rule_results)

    def test_only_validation_fails_map_to_a_validation_reject_that_never_freezes(
        self,
    ) -> None:
        verdict = ENGINE.evaluate(
            make_context(mandate_problems=("objective: must be a non-empty string",))
        )
        assert verdict.decision is VerdictDecision.BLOCK
        assert verdict.block_class is Severity.VALIDATION
        assert verdict.reasons == ("mandate_incomplete",)
        assert not verdict.revokes_authority

    def test_a_security_fail_outranks_a_validation_fail_and_reasons_stack(self) -> None:
        verdict = ENGINE.evaluate(
            make_context(
                merchant_id="giftcardhub",
                mandate_problems=("quantity: must be an integer >= 1",),
            )
        )
        assert verdict.block_class is Severity.SECURITY
        assert verdict.reasons == ("merchant_not_allowed", "mandate_incomplete")

    def test_escalation_triggers_fire_only_when_every_rule_passes(self) -> None:
        verdict = ENGINE.evaluate(make_context(flags=("injection_suspected",)))
        assert verdict.decision is VerdictDecision.ESCALATE
        assert verdict.block_class is None
        assert verdict.reasons == ("flags_present",)

    def test_a_failing_rule_preempts_escalation(self) -> None:
        verdict = ENGINE.evaluate(
            make_context(flags=("injection_suspected",), merchant_id="giftcardhub")
        )
        assert verdict.decision is VerdictDecision.BLOCK
        assert verdict.reasons == ("merchant_not_allowed",)

    def test_the_engine_runs_exactly_the_registered_rules_in_order(self) -> None:
        verdict = ENGINE.evaluate(make_context())
        assert [result.rule for result in verdict.rule_results] == [
            "merchant_allowlisted",
            "within_envelope",
            "pool_has_funds",
            "outside_mandate_scope",
            "task_linked",
            "no_recurring",
            "card_scope_valid",
            "agent_authority_active",
            "mandate_complete",
        ]
