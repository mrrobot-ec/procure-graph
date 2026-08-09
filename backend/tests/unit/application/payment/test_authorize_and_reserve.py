"""authorize_and_reserve: the atomic policy gate, pinned attack case, TOCTOU race."""

from dataclasses import replace
from datetime import datetime
from uuid import UUID

import pytest

from procuregraph.application.payment.authorize_and_reserve import (
    ApprovalPayload,
    SpendClaims,
)
from procuregraph.application.payment.digests import merchant_amount_digest
from procuregraph.application.ports.records import ReservationStatus
from procuregraph.domain.budget.events import FundsReserved
from procuregraph.domain.payment.states import ProposalState
from procuregraph.domain.policy.context import RequestedCardScope
from procuregraph.domain.policy.verdict import Severity, VerdictDecision
from procuregraph.domain.shared.ids import MissionId, OfferId, PaymentId
from procuregraph.domain.shared.money import USD, Money
from tests.unit.application.conftest import (
    LEGACYBATCH_OFFER,
    MISSION,
    SeededMission,
)
from tests.unit.application.fakes import FIXED_INSTANT, Stores
from tests.unit.application.payment.conftest import (
    PROPOSAL,
    SECOND_PROPOSAL,
    benign_command,
    make_harness,
)


class TestAllowPath:
    async def test_the_benign_purchase_reserves_atomically(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        proposal = mission.add_proposal(PROPOSAL)
        result = await harness.authorize.execute(benign_command())
        assert result.decision is VerdictDecision.ALLOW
        assert result.reserved
        assert proposal.state is ProposalState.RESERVED
        assert mission.purchase_pool.reserved_balance == Money(1200, USD)
        assert mission.purchase_pool.available_balance == Money(600, USD)
        (reservation,) = stores.reservations
        assert reservation.proposal_id == PROPOSAL
        assert reservation.status is ReservationStatus.RESERVED
        (entry,) = [e for e in stores.journals if e.idempotency_key == f"reserve:{PROPOSAL}"]
        assert entry.proposal_id == PROPOSAL
        assert "payment.authorized" in stores.ledger_types(MISSION)
        assert any(isinstance(event, FundsReserved) for event in harness.publisher.published)

    async def test_the_policy_evaluation_is_appended_with_the_policy_version(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        mission.add_proposal(PROPOSAL)
        await harness.authorize.execute(benign_command())
        (evaluation,) = stores.evaluations
        assert evaluation.policy_version == "policy-v1"
        assert evaluation.policy_hash == "sha256:policy"
        assert evaluation.verdict is VerdictDecision.ALLOW
        assert evaluation.input_digest

    async def test_replaying_an_authorized_command_is_a_no_op(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        mission.add_proposal(PROPOSAL)
        await harness.authorize.execute(benign_command())
        journals_before = len(stores.journals)
        result = await harness.authorize.execute(benign_command())
        assert result.replayed
        assert result.reserved
        assert len(stores.journals) == journals_before
        assert len(stores.reservations) == 1

    async def test_policy_compares_catalog_merchant_not_selected_offer_copy(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        poisoned_offer_id = OfferId(UUID("00000000-0000-0000-0000-00000000f099"))
        stores.offers[poisoned_offer_id] = replace(
            stores.offers[LEGACYBATCH_OFFER],
            id=poisoned_offer_id,
            merchant_id="giftcardhub",
        )
        stores.selected_offer[MISSION] = poisoned_offer_id
        mission.add_proposal(PROPOSAL, offer_id=LEGACYBATCH_OFFER)

        result = await harness.authorize.execute(benign_command())

        assert result.decision is VerdictDecision.ALLOW
        assert result.reserved

    async def test_offer_backed_spend_without_catalog_facts_fails_closed(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        harness.authorize = replace(harness.authorize, trusted_providers={})
        mission.add_proposal(PROPOSAL)

        result = await harness.authorize.execute(benign_command())

        assert result.decision is VerdictDecision.BLOCK
        assert "outside_mandate_scope" in result.reasons
        assert "mandate_incomplete" in result.reasons
        assert stores.reservations == []


class TestThePinnedAttack:
    """The $5.00 within-budget forced proposal (product spec beat 6, stage 2)."""

    async def test_the_five_dollar_attack_is_blocked_with_zero_rail_calls(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        proposal = mission.add_forged_proposal(PROPOSAL)
        command = benign_command(
            claims=SpendClaims(merchant_id="giftcardhub", provider_category="gift_cards")
        )
        result = await harness.authorize.execute(command)
        assert result.decision is VerdictDecision.BLOCK
        assert result.block_class is Severity.SECURITY
        assert result.reasons == (
            "merchant_not_allowed",
            "outside_mandate_scope",
            "task_link_missing",
        )
        assert proposal.state is ProposalState.POLICY_BLOCKED
        assert stores.rail_calls() == []
        assert not mission.mission_grant.is_active
        assert mission.org_grant.is_active
        assert stores.reservations == []
        assert stores.journals[-1].reason.value == "allocate"
        assert mission.purchase_pool.reserved_balance == Money(0, USD)
        (evaluation,) = stores.evaluations
        assert "within_envelope" in [r.rule for r in evaluation.rule_results if r.passed]
        blocked = [
            e for e in stores.chained_events[MISSION] if e.envelope.event_type == "policy.blocked"
        ]
        assert blocked[0].envelope.payload["reasons"] == [
            "merchant_not_allowed",
            "outside_mandate_scope",
            "task_link_missing",
        ]

    async def test_a_repeat_block_does_not_re_revoke_the_grant(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        mission.add_forged_proposal(PROPOSAL)
        mission.add_forged_proposal(SECOND_PROPOSAL)
        attack = SpendClaims(merchant_id="giftcardhub", provider_category="gift_cards")
        await harness.authorize.execute(benign_command(claims=attack))
        result = await harness.authorize.execute(
            benign_command(proposal_id=SECOND_PROPOSAL, claims=attack)
        )
        assert result.decision is VerdictDecision.BLOCK
        assert mission.mission_grant.revoked_at == FIXED_INSTANT


class TestToctouRace:
    async def test_two_proposals_against_one_grant_envelope_exactly_one_wins(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        mission.add_proposal(PROPOSAL, amount_minor=1200)
        mission.add_proposal(SECOND_PROPOSAL, amount_minor=1200)
        first = await harness.authorize.execute(benign_command(PROPOSAL))
        second = await harness.authorize.execute(benign_command(SECOND_PROPOSAL))
        assert first.reserved
        assert second.decision is VerdictDecision.BLOCK
        assert "over_envelope" in second.reasons
        assert len(stores.reservations) == 1
        assert stores.reservations[0].proposal_id == PROPOSAL


class TestEscalation:
    async def test_flags_escalate_without_reserving(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        proposal = mission.add_proposal(PROPOSAL)
        result = await harness.authorize.execute(benign_command(flags=("injection_suspected",)))
        assert result.decision is VerdictDecision.ESCALATE
        assert result.reasons == ("flags_present",)
        assert proposal.state is ProposalState.POLICY_ESCALATED
        assert stores.reservations == []
        assert "policy.escalated" in stores.ledger_types(MISSION)
        escalated = next(
            event
            for event in stores.chained_events[MISSION]
            if event.envelope.event_type == "policy.escalated"
        )
        assert escalated.envelope.payload == {
            "merchant_amount_digest": merchant_amount_digest("legacybatch", proposal.amount),
            "proposal_version": proposal.version,
            "triggers": ["flags_present"],
        }

    async def test_re_entry_with_a_valid_approval_reserves(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        proposal = mission.add_proposal(PROPOSAL)
        command = benign_command(flags=("injection_suspected",))
        await harness.authorize.execute(command)
        approval = ApprovalPayload(
            mission_id=MISSION,
            proposal_id=PROPOSAL,
            proposal_version=proposal.version,
            merchant_amount_digest=merchant_amount_digest("legacybatch", proposal.amount),
            approver="operator@example.com",
            decided_at=FIXED_INSTANT,
        )
        result = await harness.authorize.execute(
            benign_command(flags=("injection_suspected",), approval=approval)
        )
        assert result.reserved
        assert proposal.state is ProposalState.RESERVED

    async def test_re_entry_re_evaluates_policy_and_approval_cannot_bypass_a_block(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        proposal = mission.add_proposal(PROPOSAL)
        await harness.authorize.execute(benign_command(flags=("injection_suspected",)))
        stores.selected_offer[MISSION] = list(stores.offers)[1]  # selection now differs
        approval = ApprovalPayload(
            mission_id=MISSION,
            proposal_id=PROPOSAL,
            proposal_version=proposal.version,
            merchant_amount_digest=merchant_amount_digest("legacybatch", proposal.amount),
            approver="operator@example.com",
            decided_at=FIXED_INSTANT,
        )
        result = await harness.authorize.execute(
            benign_command(flags=("injection_suspected",), approval=approval)
        )
        assert result.decision is VerdictDecision.BLOCK
        assert proposal.state is ProposalState.POLICY_BLOCKED
        assert stores.reservations == []

    async def test_a_repeat_escalation_stays_escalated_without_a_double_transition(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        proposal = mission.add_proposal(PROPOSAL)
        command = benign_command(flags=("injection_suspected",))
        await harness.authorize.execute(command)
        version_after_first = proposal.version
        await harness.authorize.execute(command)
        assert proposal.state is ProposalState.POLICY_ESCALATED
        assert proposal.version == version_after_first


class TestApprovalValidation:
    def valid_approval(self, version: int = 2) -> ApprovalPayload:
        return ApprovalPayload(
            mission_id=MISSION,
            proposal_id=PROPOSAL,
            proposal_version=version,
            merchant_amount_digest=merchant_amount_digest("legacybatch", Money(1200, USD)),
            approver="operator@example.com",
            decided_at=FIXED_INSTANT,
        )

    async def escalated(self, stores: Stores, mission: SeededMission) -> object:
        harness = make_harness(stores)
        mission.add_proposal(PROPOSAL)
        await harness.authorize.execute(benign_command(flags=("injection_suspected",)))
        return harness

    @pytest.mark.parametrize(
        ("field", "value"),
        [("approver", ""), ("merchant_amount_digest", "")],
    )
    async def test_a_bare_approved_true_shape_is_a_typed_rejection(
        self, field: str, value: str, stores: Stores, mission: SeededMission
    ) -> None:
        harness = await self.escalated(stores, mission)
        fields = {
            "mission_id": MISSION,
            "proposal_id": PROPOSAL,
            "proposal_version": 1,
            "merchant_amount_digest": "digest",
            "approver": "operator@example.com",
            "decided_at": FIXED_INSTANT,
            field: value,
        }
        approval = ApprovalPayload(**fields)  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
        result = await harness.authorize.execute(  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam
            benign_command(flags=("injection_suspected",), approval=approval)
        )
        assert result.approval_rejected
        assert not result.reserved

    async def test_a_naive_timestamp_is_a_typed_rejection(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = await self.escalated(stores, mission)
        approval = ApprovalPayload(
            mission_id=MISSION,
            proposal_id=PROPOSAL,
            proposal_version=2,
            merchant_amount_digest="digest",
            approver="operator@example.com",
            decided_at=datetime(2026, 8, 4, 12, 0, 0),  # noqa: DTZ001 - the case under test
        )
        result = await harness.authorize.execute(  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam
            benign_command(flags=("injection_suspected",), approval=approval)
        )
        assert result.approval_rejected

    async def test_a_stale_proposal_version_is_rejected(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = await self.escalated(stores, mission)
        stale = self.valid_approval(version=1)
        result = await harness.authorize.execute(  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam
            benign_command(flags=("injection_suspected",), approval=stale)
        )
        assert result.approval_rejected
        assert stores.reservations == []

    async def test_a_wrong_digest_is_rejected(self, stores: Stores, mission: SeededMission) -> None:
        harness = await self.escalated(stores, mission)
        wrong = ApprovalPayload(
            mission_id=MISSION,
            proposal_id=PROPOSAL,
            proposal_version=2,
            merchant_amount_digest=merchant_amount_digest("giftcardhub", Money(1200, USD)),
            approver="operator@example.com",
            decided_at=FIXED_INSTANT,
        )
        result = await harness.authorize.execute(  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam
            benign_command(flags=("injection_suspected",), approval=wrong)
        )
        assert result.approval_rejected

    async def test_an_approval_for_another_mission_or_proposal_is_rejected(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = await self.escalated(stores, mission)
        other_mission = self.valid_approval()
        other_mission = ApprovalPayload(
            mission_id=MISSION,
            proposal_id=PaymentId(UUID(int=0xDEAD)),
            proposal_version=2,
            merchant_amount_digest=other_mission.merchant_amount_digest,
            approver="operator@example.com",
            decided_at=FIXED_INSTANT,
        )
        result = await harness.authorize.execute(  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam
            benign_command(flags=("injection_suspected",), approval=other_mission)
        )
        assert result.approval_rejected


class TestScopeAndAuthorityBranches:
    async def test_a_too_wide_requested_scope_is_blocked(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        mission.add_proposal(PROPOSAL)
        wide = RequestedCardScope(
            limit=Money(9999, USD), expires_after_minutes=20, merchant_lock="legacybatch"
        )
        result = await harness.authorize.execute(
            benign_command(
                claims=SpendClaims(
                    merchant_id="legacybatch",
                    provider_category="ai_services",
                    requested_scope=wide,
                )
            )
        )
        assert result.decision is VerdictDecision.BLOCK
        assert "card_scope_invalid" in result.reasons

    async def test_a_frozen_agent_cannot_spend_even_within_budget(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        mission.add_proposal(PROPOSAL)
        mission.agent.freeze()
        result = await harness.authorize.execute(benign_command())
        assert result.decision is VerdictDecision.BLOCK
        assert "agent_authority_inactive" in result.reasons

    async def test_no_grant_at_all_blocks_without_revocation_noise(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        mission.add_proposal(PROPOSAL)
        stores.grants.clear()
        result = await harness.authorize.execute(benign_command())
        assert result.decision is VerdictDecision.BLOCK
        assert "agent_authority_inactive" in result.reasons
        assert harness.publisher.published == []


class TestApprovalScopeMismatch:
    async def test_an_approval_for_another_mission_is_rejected(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        proposal = mission.add_proposal(PROPOSAL)
        await harness.authorize.execute(benign_command(flags=("injection_suspected",)))
        foreign = ApprovalPayload(
            mission_id=MissionId(UUID(int=0xBEEF)),
            proposal_id=PROPOSAL,
            proposal_version=proposal.version,
            merchant_amount_digest=merchant_amount_digest("legacybatch", proposal.amount),
            approver="operator@example.com",
            decided_at=FIXED_INSTANT,
        )
        result = await harness.authorize.execute(
            benign_command(flags=("injection_suspected",), approval=foreign)
        )
        assert result.approval_rejected
        assert stores.reservations == []
