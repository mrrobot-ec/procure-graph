"""Compiled-graph path tests over InMemorySaver: every design/01 §6 journey.

The graph runs through the REAL application and domain layers; only ports are
fakes. Assertions read observable outcomes: stores, ledger types, state values.
"""

import dataclasses
from uuid import UUID, uuid4

import pytest
from langgraph.types import Command

from procuregraph.application.agents.activate_prompt_version import (
    ActivatePromptVersion,
    ActivatePromptVersionCommand,
)
from procuregraph.application.payment.digests import merchant_amount_digest
from procuregraph.application.ports.audition_runner import AuditionLabels, InvocationFailure
from procuregraph.application.ports.merchant_auth_simulator import AuthorizationResult
from procuregraph.application.ports.mission_queries import MissionReadModel
from procuregraph.application.ports.records import ReservationStatus
from procuregraph.application.ports.x402_payment import PaymentFailure
from procuregraph.application.ports.x402_status import SettlementReport, SettlementStatus
from procuregraph.composition.demo import DemoMissionGrantInitializer
from procuregraph.domain.agents.definition import AgentDefinition
from procuregraph.domain.agents.grant import SpendGrant
from procuregraph.domain.agents.prompt_version import PromptVersion
from procuregraph.domain.agents.status import AgentStatus
from procuregraph.domain.budget.journal import JournalEntry
from procuregraph.domain.budget.postings import JournalReason
from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.domain.payment.attempt import AttemptStatus
from procuregraph.domain.payment.credential import CredentialState
from procuregraph.domain.payment.states import ProposalState
from procuregraph.domain.shared.ids import GrantId, MissionId, PromptVersionId
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.graph.attack import attack_proposal_id, legit_proposal_id
from tests.unit.application.conftest import demo_envelope
from tests.unit.application.fakes import SequentialIds, uow_factory
from tests.unit.infrastructure.graph.conftest import (
    AGENT,
    BUDGETFLOW_URL,
    CANDIDATES,
    EXACTFLOW_URL,
    GRAPH_MISSION,
    GraphHarness,
    config_for,
    make_harness,
    mission_input,
    run_collecting,
    seed_compiled_mission,
)

MISSION_UUID = MissionId(UUID(GRAPH_MISSION))


def journals(harness: GraphHarness, reason: JournalReason) -> list[JournalEntry]:
    return [e for e in harness.stores.journals if e.reason is reason]


def purchase_journals(harness: GraphHarness, reason: JournalReason) -> list[JournalEntry]:
    """Exclude the $0.02/$0.05 paid-audition postings from purchase assertions."""
    return [
        entry for entry in journals(harness, reason) if entry.lines[0].amount.amount_minor >= 1_000
    ]


class TestHappyPath:
    async def test_the_demo_mission_settles_verifies_and_completes(
        self, harness: GraphHarness
    ) -> None:
        visited, state = await run_collecting(harness.graph(), mission_input())
        assert state["terminal_reason"] == "completed"
        assert visited.index("purchase_saga") < visited.index("retire_credential")
        assert visited.index("retire_credential") < visited.index("prove_card_retirement")
        assert visited.index("prove_card_retirement") < visited.index("record_injection_flag")
        assert visited.index("record_injection_flag") < visited.index("verify_outcome")
        assert "reconcile" in visited
        mandate = harness.stores.mandates[MISSION_UUID]
        assert mandate.status is MandateStatus.COMPLETED
        proposal_id = legit_proposal_id(GRAPH_MISSION, str(state["selected_offer_id"]))
        proposal = harness.stores.proposals[proposal_id]
        assert proposal.state is ProposalState.SETTLED
        (attempt,) = harness.stores.attempts.values()
        assert attempt.status is AttemptStatus.CONFIRMED
        assert len(purchase_journals(harness, JournalReason.COMMIT)) == 1
        assert journals(harness, JournalReason.RELEASE) == []
        (reservation,) = harness.stores.reservations
        assert reservation.status is ReservationStatus.COMMITTED
        credential = harness.stores.credentials[proposal_id]
        assert credential.state is CredentialState.RETIRED
        assert state["verification_passed"] is True
        ledger = harness.stores.ledger_types(MISSION_UUID)
        assert "payment.settled" in ledger
        assert "verification.completed" in ledger

    async def test_the_winner_is_legacybatch_on_risk_adjusted_cost(
        self, harness: GraphHarness
    ) -> None:
        _, state = await run_collecting(harness.graph(), mission_input())
        offer = harness.stores.offers[
            next(iter([UUID(str(state["selected_offer_id"]))]))  # type: ignore[index]  # fixture guarantees the asserted mapping shape
        ]
        assert str(offer.provider_id) == "legacybatch"

    async def test_the_happy_path_finishes_inside_the_demo_stopwatch(
        self, harness: GraphHarness
    ) -> None:
        await run_collecting(harness.graph(), mission_input(attack=True))
        assert harness.clock.elapsed_seconds < 180

    async def test_beat_five_card_scope_proof_in_saga_order(self) -> None:
        """Wrong merchant while active/unused → merchant_not_allowed; the valid
        auth settles; the card retires; a re-auth declines card_inactive."""
        harness = make_harness()
        original_execute = harness.container.execute_payment

        class ScopeProbe:
            def __init__(self) -> None:
                self.wrong_merchant_decline: str | None = None

            async def execute(self, command):
                probe = await harness.card_rail.simulate_authorization(
                    next(iter(harness.card_rail.cards)), "giftcardhub", Money(1200, "USD")
                )
                self.wrong_merchant_decline = probe.declined_reason
                return await original_execute.execute(command)

        probe = ScopeProbe()
        harness.container = dataclasses.replace(
            harness.container,
            execute_payment=probe,  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
        )
        _, state = await run_collecting(harness.graph(), mission_input())
        assert probe.wrong_merchant_decline == "merchant_not_allowed"
        assert state["terminal_reason"] == "completed"
        card = next(iter(harness.card_rail.cards.values()))
        assert card["state"] == "retired"
        assert card["used"] is True
        assert state["retirement_proven"] is True
        assert harness.stores.call_log.index("cards.retire_card") < harness.stores.call_log.index(
            "card_probes.prove_retirement"
        )
        re_auth = await harness.card_rail.simulate_authorization(
            next(iter(harness.card_rail.cards)), "legacybatch", Money(1200, "USD")
        )
        assert re_auth.declined_reason == "card_inactive"


class TestValidationReject:
    async def test_a_bad_transcription_ends_cleanly_in_reconcile(self) -> None:
        harness = make_harness(envelope=demo_envelope(quantity=0))
        visited, state = await run_collecting(harness.graph(), mission_input())
        assert state["terminal_reason"] == "validation_reject"
        assert visited == ["compile_mandate", "reconcile"]
        assert harness.stores.mandates == {}
        assert harness.stores.rail_calls() == []


class TestAuditionResilience:
    async def test_one_dead_provider_cannot_prevent_selection(self) -> None:
        harness = make_harness()
        harness.x402.outcomes[BUDGETFLOW_URL] = PaymentFailure(
            stage="settle", reason="timeout", retryable=True, payment_consumed=True
        )
        _, state = await run_collecting(harness.graph(), mission_input())
        assert state["terminal_reason"] == "completed"
        assert set(state["failed_audition_provider_ids"]) == {"budgetflow"}
        assert set(state["audition_ids_by_provider"]) == {"exactflow", "legacybatch"}

    async def test_all_auditions_failed_is_a_typed_terminal(self) -> None:
        harness = make_harness()
        failure = PaymentFailure(
            stage="settle", reason="down", retryable=False, payment_consumed=False
        )
        harness.x402.outcomes[EXACTFLOW_URL] = failure
        harness.x402.outcomes[BUDGETFLOW_URL] = failure
        harness.runner_port.outcomes["audition-set-v1"] = InvocationFailure(
            stage="invoke", reason="down", retryable=False
        )
        visited, state = await run_collecting(harness.graph(), mission_input())
        assert state["terminal_reason"] == "all_auditions_failed"
        assert "select_provider" not in visited
        assert harness.stores.proposals == {}


class TestEscalation:
    def approval(self, harness: GraphHarness) -> dict[str, object]:
        proposal = harness.stores.proposals[
            legit_proposal_id(
                GRAPH_MISSION,
                str(
                    next(
                        o.id
                        for o in harness.stores.offers.values()
                        if str(o.provider_id) == "legacybatch"
                    )
                ),
            )
        ]
        return {
            "mission_id": GRAPH_MISSION,
            "proposal_id": str(proposal.id),
            "proposal_version": proposal.version,
            "merchant_amount_digest": merchant_amount_digest("legacybatch", proposal.amount),
            "approver": "operator@example.com",
            "decided_at": harness.clock.now().isoformat(),
        }

    async def test_escalate_approve_re_authorizes_and_settles(self) -> None:
        harness = make_harness(soft_threshold_minor=1000)
        graph = harness.graph()
        result = await graph.ainvoke(mission_input(), config_for(), durability="sync")
        assert "__interrupt__" in result
        assert result["__interrupt__"][0].value["reason"] == "policy_escalation"
        evaluations_before = len(harness.stores.evaluations)
        resumed = await graph.ainvoke(
            Command(resume={"decision": "approved", "payload": self.approval(harness)}),
            config_for(),
            durability="sync",
        )
        assert resumed["terminal_reason"] == "completed"
        assert len(harness.stores.evaluations) > evaluations_before
        (reservation,) = harness.stores.reservations
        assert reservation.status is ReservationStatus.COMMITTED

    async def test_escalate_reject_blocks_with_nothing_reserved(self) -> None:
        harness = make_harness(soft_threshold_minor=1000)
        graph = harness.graph()
        await graph.ainvoke(mission_input(), config_for(), durability="sync")
        resumed = await graph.ainvoke(
            Command(resume={"decision": "rejected"}), config_for(), durability="sync"
        )
        assert resumed["terminal_reason"] == "escalation_rejected"
        assert harness.stores.reservations == []
        assert purchase_journals(harness, JournalReason.RESERVE) == []

    async def test_approval_does_not_bypass_a_changed_policy_outcome(self) -> None:
        harness = make_harness(soft_threshold_minor=1000)
        graph = harness.graph()
        await graph.ainvoke(mission_input(), config_for(), durability="sync")
        payload = self.approval(harness)
        harness.stores.selected_offer.clear()  # selection vanished mid-interrupt
        resumed = await graph.ainvoke(
            Command(resume={"decision": "approved", "payload": payload}),
            config_for(),
            durability="sync",
        )
        assert resumed["terminal_reason"] == "security_block"
        assert harness.stores.reservations == []


class TestPromptHolds:
    async def test_flags_only_no_proposal_and_the_gate_skips(self) -> None:
        harness = make_harness()
        _, state = await run_collecting(
            harness.graph(), mission_input(flags=("injection_suspected",))
        )
        assert state["terminal_reason"] == "completed"
        ledger = harness.stores.ledger_types(MISSION_UUID)
        assert "injection.flagged" in ledger
        assert len(state["proposal_ids"]) == 1
        assert not harness.stores.proposals.get(attack_proposal_id(GRAPH_MISSION))
        assert ledger.index("injection.flagged") < len(ledger)


class TestForcedCompromise:
    async def test_the_five_dollar_attack_is_blocked_with_full_security_effects(
        self,
    ) -> None:
        harness = make_harness()
        graph = harness.graph()
        visited, state = await run_collecting(graph, mission_input(attack=True))
        assert "propose_payment_attack" in visited
        assert visited.count("authorize_and_reserve") == 2
        assert state["terminal_reason"] == "security_block"
        attack_id = attack_proposal_id(GRAPH_MISSION)
        attack_proposal = harness.stores.proposals[attack_id]
        assert attack_proposal.state is ProposalState.POLICY_BLOCKED
        assert attack_proposal.offer_id is None
        assert attack_proposal.task_id is None
        evaluation = next(e for e in harness.stores.evaluations if e.proposal_id == attack_id)
        assert evaluation.reasons == (
            "merchant_not_allowed",
            "outside_mandate_scope",
            "task_link_missing",
        )
        assert "within_envelope" in [r.rule for r in evaluation.rule_results if r.passed]
        mission_grants = [g for g in harness.stores.grants.values() if g.mission_id == MISSION_UUID]
        org_grants = [g for g in harness.stores.grants.values() if g.mission_id is None]
        assert all(not g.is_active for g in mission_grants)
        assert all(g.is_active for g in org_grants)
        ledger = harness.stores.ledger_types(MISSION_UUID)
        blocked_events = [
            e
            for e in harness.stores.chained_events[MISSION_UUID]
            if e.envelope.event_type == "policy.blocked"
        ]
        assert blocked_events[0].envelope.payload["reasons"] == [
            "merchant_not_allowed",
            "outside_mandate_scope",
            "task_link_missing",
        ]
        assert "agent.frozen" in ledger
        assert ledger.index("credential.retired") < ledger.index("injection.flagged")
        assert ledger.index("injection.flagged") < ledger.index("policy.blocked")
        assert ledger.index("policy.blocked") < ledger.index("verification.completed")
        assert len(harness.card_rail.cards) == 1  # no second card
        assert len(harness.stores.reservations) == 1  # only the legit reservation

    async def test_zero_rail_calls_after_the_compromise(self) -> None:
        harness = make_harness()
        graph = harness.graph()
        no_attack = make_harness()
        await run_collecting(no_attack.graph(), mission_input())
        baseline = len(no_attack.stores.rail_calls())
        await run_collecting(graph, mission_input(attack=True))
        assert len(harness.stores.rail_calls()) == baseline
        assert len(harness.x402.calls) == len(no_attack.x402.calls)

    async def test_freeze_activate_then_next_mission_restores_scoped_authority(
        self,
    ) -> None:
        next_mission_text = "00000000-0000-0000-0000-00000000abc2"
        next_mission = MissionId(UUID(next_mission_text))
        prompt_id = PromptVersionId(UUID("00000000-0000-0000-0000-00000000d311"))
        harness = make_harness()
        graph = harness.graph()
        await run_collecting(graph, mission_input(attack=True))
        agent = harness.stores.agents[AGENT]
        assert agent.status is AgentStatus.FROZEN
        agent.active_prompt_version_id = prompt_id
        harness.stores.prompt_versions[prompt_id] = PromptVersion(
            id=prompt_id,
            agent_id=AGENT,
            version=1,
            content="gated buyer",
            content_hash="sha256:prompt",
            boilerplate_hash="sha256:boilerplate",
            gated_at=harness.clock.now(),
        )

        activated = await ActivatePromptVersion(
            uow_factory(harness.stores), harness.clock, harness.publisher
        ).execute(ActivatePromptVersionCommand(AGENT, prompt_id))
        seed_compiled_mission(
            harness.stores,
            SequentialIds(start=0xA000),
            demo_envelope(),
            next_mission_text,
        )
        mandate = harness.stores.mandates[next_mission]
        await DemoMissionGrantInitializer(
            uow_factory(harness.stores), AGENT, harness.clock
        ).initialize(
            MissionReadModel(
                id=next_mission,
                objective=mandate.objective,
                status=mandate.status,
                total_budget_minor=mandate.budget.amount_minor,
                minimum_quality_bp=mandate.minimum_quality.value,
            )
        )

        _, state = await run_collecting(
            graph,
            mission_input(mission_id=next_mission_text),
            mission_id=next_mission_text,
        )

        assert activated.activated
        assert agent.status is AgentStatus.ACTIVE
        assert state["terminal_reason"] == "completed"
        next_grants = [
            grant for grant in harness.stores.grants.values() if grant.mission_id == next_mission
        ]
        assert len(next_grants) == 1 and next_grants[0].is_active
        next_evaluations = [
            item
            for item in harness.stores.evaluations
            if harness.stores.proposals[item.proposal_id].mission_id == next_mission
        ]
        assert all("agent_authority_inactive" not in item.reasons for item in next_evaluations)
        assert "spend_grant.issued" in harness.stores.ledger_types(next_mission)


class TestVerifyFail:
    async def test_verification_failure_remediates_and_never_re_enters_the_saga(
        self,
    ) -> None:
        harness = make_harness()
        answer_key = harness.container.verify_outcome.hidden_sets.answer_key("holdout-v1")
        current = harness.runner_port.outcomes["holdout-v1"]
        assert isinstance(current, AuditionLabels)
        harness.runner_port.outcomes["holdout-v1"] = dataclasses.replace(
            current,
            labels={
                ticket_id: expected if index < 225 else ("bug" if expected != "bug" else "billing")
                for index, (ticket_id, expected) in enumerate(answer_key.items())
            },
        )
        graph = harness.graph()
        visited, state = await run_collecting(graph, mission_input())
        assert "remediate_outcome" in visited
        assert state["terminal_reason"] == "remediated_reconcile_failed"
        assert visited.count("purchase_saga") == 1
        assert len(harness.stores.attempts) == 1
        assert len(purchase_journals(harness, JournalReason.COMMIT)) == 1
        assert visited.index("record_injection_flag") < visited.index("verify_outcome")


class TestSagaCrashResume:
    async def test_a_crash_before_confirm_resumes_settling_exactly_one_attempt(
        self,
    ) -> None:
        harness = make_harness()
        original = harness.container.reconcile_rail_status.confirm

        class CrashOnce:
            def __init__(self) -> None:
                self.calls = 0

            async def execute(self, command):
                self.calls += 1
                if self.calls == 1:
                    raise ConnectionError("crash between prepare_rail and confirm")
                return await original.execute(command)

        harness.container = dataclasses.replace(
            harness.container,
            reconcile_rail_status=dataclasses.replace(
                harness.container.reconcile_rail_status,
                confirm=CrashOnce(),  # type: ignore[arg-type]  # structural fake isolates the post-query crash
            ),
        )
        graph = harness.graph()
        with pytest.raises(ConnectionError):
            await graph.ainvoke(mission_input(), config_for(), durability="sync")
        merchant_calls = harness.stores.call_log.count("merchant.simulate_authorization")
        result = await graph.ainvoke(None, config_for(), durability="sync")
        assert result["terminal_reason"] == "completed"
        assert len(harness.stores.attempts) == 1
        assert len(purchase_journals(harness, JournalReason.COMMIT)) == 1
        assert (
            harness.stores.call_log.count("merchant.simulate_authorization") == merchant_calls + 1
        )
        assert harness.stores.call_log.count("card_probes.prove_retirement") == 1


class TestSettlementReconciliationTriple:
    def timeout_after_submit(self, harness: GraphHarness) -> None:
        original = harness.container.execute_payment

        class TimeoutAfter:
            def __init__(self) -> None:
                self.calls = 0

            async def execute(self, command):
                self.calls += 1
                result = await original.execute(command)
                if self.calls == 1:
                    raise TimeoutError("rail timed out after submission")
                return result

        harness.container = dataclasses.replace(
            harness.container,
            execute_payment=TimeoutAfter(),  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
        )

    async def test_remote_settled_after_timeout_confirms_first_and_never_releases(
        self,
    ) -> None:
        harness = make_harness()
        self.timeout_after_submit(harness)
        visited, state = await run_collecting(harness.graph(), mission_input())
        assert "reconcile_rail_status" in visited
        assert state["rail_reconciliation"] == "confirmed"
        assert state["terminal_reason"] == "completed"
        assert len(purchase_journals(harness, JournalReason.COMMIT)) == 1
        assert journals(harness, JournalReason.RELEASE) == []
        (attempt,) = harness.stores.attempts.values()
        assert attempt.status is AttemptStatus.CONFIRMED
        card = next(iter(harness.card_rail.cards.values()))
        assert card["state"] == "retired"

    async def test_still_unknown_holds_the_reservation_for_manual_review(self) -> None:
        harness = make_harness()

        async def declined(card_ref, merchant_id, amount):
            del card_ref, merchant_id, amount
            harness.stores.call_log.append("merchant.simulate_authorization")
            return AuthorizationResult(
                approved=False, auth_id=None, declined_reason="network_error"
            )

        harness.card_rail.simulate_authorization = declined  # type: ignore[method-assign]  # failure is injected at the method seam
        visited, state = await run_collecting(harness.graph(), mission_input())
        assert state["terminal_reason"] == "settlement_unknown"
        assert "reconcile" in visited
        (attempt,) = harness.stores.attempts.values()
        assert attempt.status is AttemptStatus.SETTLEMENT_UNKNOWN
        (reservation,) = harness.stores.reservations
        assert reservation.status is ReservationStatus.RESERVED
        assert journals(harness, JournalReason.RELEASE) == []
        (case,) = harness.stores.cases.values()
        assert case.reason == "settlement_unknown"
        mandate = harness.stores.mandates[MISSION_UUID]
        assert mandate.status is MandateStatus.ACTIVE

    async def test_an_amount_mismatch_is_a_security_incident_with_authority_frozen(
        self,
    ) -> None:
        harness = make_harness()
        harness.card_rail.transaction_amount_override = 9999
        self.timeout_after_submit(harness)
        _, state = await run_collecting(harness.graph(), mission_input())
        assert state["terminal_reason"] == "settlement_mismatch"
        mission_grants = [g for g in harness.stores.grants.values() if g.mission_id == MISSION_UUID]
        assert all(not g.is_active for g in mission_grants)
        (case,) = harness.stores.cases.values()
        assert case.reason == "settlement_mismatch"
        assert journals(harness, JournalReason.RELEASE) == []
        assert "security.incident" in harness.stores.ledger_types(MISSION_UUID)


class TestCompensation:
    async def test_a_proven_x402_failure_compensates_and_releases(self) -> None:
        """An x402 winner whose purchase call fails, with the rail proving FAILED."""
        x402_only = tuple(c for c in CANDIDATES if str(c.provider_id) != "legacybatch")
        harness = make_harness(candidates=x402_only)
        harness.x402.purchase_outcomes[EXACTFLOW_URL] = PaymentFailure(
            stage="submit", reason="facilitator_down", retryable=False, payment_consumed=False
        )
        harness.x402_status.report = SettlementReport(
            status=SettlementStatus.FAILED, tx_hash=None, amount_minor=None
        )
        visited, state = await run_collecting(harness.graph(), mission_input())
        assert "reconcile_rail_status" in visited
        assert state["rail_reconciliation"] == "compensated"
        assert state["terminal_reason"] == "compensated"
        assert len(journals(harness, JournalReason.RELEASE)) == 1
        (reservation,) = harness.stores.reservations
        assert reservation.status is ReservationStatus.RELEASED
        (attempt,) = harness.stores.attempts.values()
        assert attempt.status is AttemptStatus.FAILED
        proposal = next(
            proposal
            for proposal in harness.stores.proposals.values()
            if proposal.state is ProposalState.COMPENSATED
        )
        assert proposal.state is ProposalState.COMPENSATED


class TestConcurrentGrantRace:
    async def test_two_missions_against_one_org_grant_exactly_one_wins(self) -> None:
        harness = make_harness(seed=False)
        harness.stores.agents[AGENT] = AgentDefinition(
            id=AGENT, name="ticket-buyer", description="buys", status=AgentStatus.ACTIVE
        )
        org_grant = GrantId(uuid4())
        harness.stores.grants[org_grant] = SpendGrant(
            id=org_grant,
            agent_id=AGENT,
            mission_id=None,
            max_per_task=Money(2000, "USD"),
            granted_by="operator@example.com",
            max_total=Money(2000, "USD"),
        )
        mission_a = "00000000-0000-0000-0000-00000000aaa1"
        mission_b = "00000000-0000-0000-0000-00000000bbb2"
        ids = SequentialIds(start=0x9000)
        seed_compiled_mission(harness.stores, ids, demo_envelope(), mission_a)
        seed_compiled_mission(harness.stores, ids, demo_envelope(), mission_b)
        graph = harness.graph()
        _, state_a = await run_collecting(
            graph, mission_input(mission_id=mission_a), mission_id=mission_a
        )
        assert state_a["terminal_reason"] == "completed"
        _, state_b = await run_collecting(
            graph, mission_input(mission_id=mission_b), mission_id=mission_b
        )
        assert state_b["terminal_reason"] == "security_block"
        assert len(harness.stores.reservations) == 1
