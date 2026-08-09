"""reconcile_rail_status: all four branches — settled, failed, unknown, mismatch."""

from datetime import timedelta
from uuid import UUID

import pytest

from procuregraph.application.payment.execute_payment import ExecutePaymentCommand
from procuregraph.application.payment.reconcile_rail_status import (
    ReconcileBranch,
    ReconcileRailStatusCommand,
)
from procuregraph.application.ports.card_transactions_query import (
    CardAuthStatus,
    CardTransaction,
)
from procuregraph.application.ports.rail_operations import (
    RailOperationStatus,
    RailOperationType,
)
from procuregraph.application.ports.x402_status import SettlementReport, SettlementStatus
from procuregraph.domain.payment.attempt import AttemptStatus
from procuregraph.domain.payment.credential import CredentialState
from procuregraph.domain.payment.events import SettlementUnknown
from procuregraph.domain.payment.states import ProposalState
from procuregraph.domain.shared.ids import AttemptId
from tests.unit.application.conftest import AGENT, EXACTFLOW_OFFER, MISSION, SeededMission
from tests.unit.application.fakes import FIXED_INSTANT, Stores
from tests.unit.application.payment.conftest import (
    PROPOSAL,
    PaymentHarness,
    benign_command,
    executing_rain_payment,
    make_harness,
)


def attempt_id(stores: Stores) -> AttemptId:
    (attempt,) = stores.attempts.values()
    return attempt.id


def command(stores: Stores) -> ReconcileRailStatusCommand:
    return ReconcileRailStatusCommand(
        mission_id=MISSION, attempt_id=attempt_id(stores), agent_id=AGENT
    )


async def executing_x402_payment(harness: PaymentHarness, mission: SeededMission) -> None:
    mission.add_proposal(PROPOSAL, amount_minor=1800, offer_id=EXACTFLOW_OFFER)
    mission.stores.selected_offer[MISSION] = EXACTFLOW_OFFER
    await harness.authorize.execute(benign_command())
    await harness.execute.execute(
        ExecutePaymentCommand(
            mission_id=MISSION,
            proposal_id=PROPOSAL,
        )
    )


class TestSettledBranch:
    async def test_settled_without_a_reference_is_held_unknown(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_x402_payment(harness, mission)
        harness.x402_status.report = SettlementReport(
            status=SettlementStatus.SETTLED, tx_hash=None, amount_minor=1800
        )

        result = await harness.reconcile.execute(command(stores))

        assert result.branch is ReconcileBranch.HELD_UNKNOWN
        assert stores.attempts[attempt_id(stores)].status is AttemptStatus.SETTLEMENT_UNKNOWN

    async def test_a_settled_x402_report_confirms_first(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_x402_payment(harness, mission)
        harness.x402_status.report = SettlementReport(
            status=SettlementStatus.SETTLED, tx_hash="0xfeed", amount_minor=1800
        )
        result = await harness.reconcile.execute(command(stores))
        assert result.branch is ReconcileBranch.CONFIRMED
        assert result.external_ref == "0xfeed"
        assert stores.attempts[attempt_id(stores)].status is AttemptStatus.CONFIRMED
        assert stores.proposals[PROPOSAL].state is ProposalState.SETTLED

    async def test_a_settled_card_transaction_confirms(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.card_transactions.transactions = (
            CardTransaction(
                auth_id="auth-1",
                merchant_id="legacybatch",
                amount_minor=1200,
                status=CardAuthStatus.SETTLED,
            ),
        )
        result = await harness.reconcile.execute(command(stores))
        assert result.branch is ReconcileBranch.CONFIRMED
        assert stores.proposals[PROPOSAL].state is ProposalState.SETTLED

    async def test_tagged_probe_is_ignored_in_favor_of_the_exact_proposal_transaction(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.card_transactions.transactions = (
            CardTransaction(
                "probe-decline",
                "giftcardhub",
                1200,
                CardAuthStatus.DECLINED,
                f"probe:active_scope:{PROPOSAL}",
            ),
            CardTransaction(
                "auth-real",
                "legacybatch",
                1200,
                CardAuthStatus.SETTLED,
                f"attempt:{PROPOSAL}",
            ),
        )

        result = await harness.reconcile.execute(command(stores))

        assert result == type(result)(ReconcileBranch.CONFIRMED, "auth-real")
        assert stores.proposals[PROPOSAL].state is ProposalState.SETTLED


class TestFailedBranch:
    async def test_a_proven_failure_compensates(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_x402_payment(harness, mission)
        harness.x402_status.report = SettlementReport(
            status=SettlementStatus.FAILED, tx_hash=None, amount_minor=None
        )
        result = await harness.reconcile.execute(command(stores))
        assert result.branch is ReconcileBranch.COMPENSATED
        assert stores.proposals[PROPOSAL].state is ProposalState.COMPENSATED

    async def test_an_authorization_then_reversal_compensates_only_after_the_typed_query(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.card_transactions.transactions = (
            CardTransaction(
                auth_id="auth-reversed",
                merchant_id="legacybatch",
                amount_minor=1200,
                status=CardAuthStatus.REVERSED,
            ),
        )

        result = await harness.reconcile.execute(command(stores))

        assert result.branch is ReconcileBranch.COMPENSATED
        assert stores.proposals[PROPOSAL].state is ProposalState.COMPENSATED
        assert mission.purchase_pool.reserved_balance.amount_minor == 0
        assert harness.cards.retired == [(f"card:issue:{PROPOSAL}", f"retire:{PROPOSAL}")]


class TestUnknownBranch:
    async def test_probe_decline_then_crash_cannot_release_the_real_reservation(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.card_transactions.transactions = (
            CardTransaction(
                auth_id="probe-decline",
                merchant_id="giftcardhub",
                amount_minor=1200,
                status=CardAuthStatus.DECLINED,
                idempotency_key=f"probe:active_scope:{PROPOSAL}",
            ),
        )

        result = await harness.reconcile.execute(command(stores))

        assert result.branch is ReconcileBranch.HELD_UNKNOWN
        assert stores.proposals[PROPOSAL].state is ProposalState.EXECUTING
        assert mission.purchase_pool.reserved_balance.amount_minor == 1200
        assert not harness.card_rollback.refunds
        assert not harness.card_rollback.reversals

    async def test_recovery_worker_resumes_an_unfinished_freeze(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.cards.on_state = lambda: (_ for _ in ()).throw(RuntimeError("crash"))
        with pytest.raises(RuntimeError, match="crash"):
            await harness.reconcile.execute(command(stores))
        operation = stores.rail_operations[-1]
        operation.lease_expires_at = FIXED_INSTANT - timedelta(seconds=1)
        harness.cards.on_state = None

        assert await harness.reconcile.recover(operation, UUID(int=42))
        assert operation.status.value == "succeeded"

    async def test_recovery_refuses_a_terminal_freeze(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        await harness.reconcile.execute(command(stores))
        assert not await harness.reconcile.recover(stores.rail_operations[-1], UUID(int=42))

    async def test_recovery_refuses_a_live_foreign_freeze_lease(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        await harness.reconcile.execute(command(stores))
        operation = stores.rail_operations[-1]
        operation.status = type(operation.status).IN_PROGRESS
        operation.owner = UUID(int=7)
        operation.lease_expires_at = FIXED_INSTANT + timedelta(seconds=1)
        assert not await harness.reconcile.recover(operation, UUID(int=42))

    async def test_a_pending_attempt_is_advanced_before_it_is_held(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        stores.attempts[attempt_id(stores)].status = AttemptStatus.PENDING

        await harness.reconcile.execute(command(stores))

        assert stores.attempts[attempt_id(stores)].status is AttemptStatus.SETTLEMENT_UNKNOWN

    async def test_legacy_freeze_payload_falls_back_to_the_request_digest(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        await harness.reconcile.execute(command(stores))
        operation = stores.rail_operations[-1]
        operation.recovery_payload = None
        assert harness.reconcile._freeze_card_ref(operation) == operation.request_digest

    async def test_existing_unfinished_freeze_is_recovered_after_a_post_call_crash(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.cards.on_freeze = lambda: (_ for _ in ()).throw(RuntimeError("crash"))
        with pytest.raises(RuntimeError, match="crash"):
            await harness.reconcile.execute(command(stores))
        operation = next(
            item
            for item in stores.rail_operations
            if item.operation_type is RailOperationType.FREEZE_CARD
        )
        operation.lease_expires_at = FIXED_INSTANT - timedelta(seconds=1)
        harness.cards.on_freeze = None

        result = await harness.reconcile.execute(command(stores))

        assert result.branch is ReconcileBranch.HELD_UNKNOWN
        assert len(harness.cards.frozen) == 1
        assert operation.status.value == "succeeded"

    async def test_unknown_holds_the_reservation_and_never_auto_compensates(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        result = await harness.reconcile.execute(command(stores))
        assert result.branch is ReconcileBranch.HELD_UNKNOWN
        attempt = stores.attempts[attempt_id(stores)]
        assert attempt.status is AttemptStatus.SETTLEMENT_UNKNOWN
        assert mission.purchase_pool.reserved_balance.amount_minor == 1200
        case = stores.cases[attempt.id]
        assert case.reason == "settlement_unknown"
        assert stores.credentials[PROPOSAL].state is CredentialState.LOCKED
        assert harness.cards.frozen == [(f"card:issue:{PROPOSAL}", f"freeze:{PROPOSAL}")]
        assert "payment.settlement_unknown" in stores.ledger_types(MISSION)
        assert any(isinstance(e, SettlementUnknown) for e in harness.publisher.published)
        assert stores.proposals[PROPOSAL].state is ProposalState.EXECUTING

    async def test_a_repeat_unknown_does_not_open_a_second_case(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        await harness.reconcile.execute(command(stores))
        cases_before = dict(stores.cases)
        result = await harness.reconcile.execute(command(stores))
        assert result.branch is ReconcileBranch.HELD_UNKNOWN
        assert stores.cases == cases_before

    async def test_a_rain_payment_without_a_credential_is_unknown(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        stores.credentials.clear()
        result = await harness.reconcile.execute(command(stores))
        assert result.branch is ReconcileBranch.HELD_UNKNOWN

    async def test_an_empty_transaction_list_is_unknown(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.card_transactions.transactions = ()
        result = await harness.reconcile.execute(command(stores))
        assert result.branch is ReconcileBranch.HELD_UNKNOWN


class TestMismatchBranch:
    async def test_an_approved_scope_probe_freezes_and_revokes_before_checkout(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        submission = next(
            operation
            for operation in stores.rail_operations
            if operation.operation_type is RailOperationType.SUBMIT_PAYMENT
        )
        submission.status = RailOperationStatus.UNKNOWN
        submission.failure_class = "scope_probe_approved"
        harness.card_transactions.transactions = (
            CardTransaction(
                auth_id="probe-auth",
                merchant_id="legacybatch",
                amount_minor=1200,
                status=CardAuthStatus.PENDING,
            ),
        )

        result = await harness.reconcile.execute(command(stores))

        assert result.branch is ReconcileBranch.SECURITY_INCIDENT
        assert result.mismatch_reason == "scope_probe_approved"
        assert stores.attempts[attempt_id(stores)].status is AttemptStatus.SETTLEMENT_UNKNOWN
        assert mission.purchase_pool.reserved_balance.amount_minor == 1200
        assert stores.cases[attempt_id(stores)].reason == "scope_probe_approved"
        assert stores.credentials[PROPOSAL].state is CredentialState.LOCKED
        assert harness.cards.frozen == [(f"card:issue:{PROPOSAL}", f"freeze:{PROPOSAL}")]
        assert not mission.mission_grant.is_active
        incident = next(
            event.envelope
            for event in stores.chained_events[MISSION]
            if event.envelope.event_type == "security.incident"
        )
        assert incident.payload["kind"] == "scope_probe_approved"
        assert incident.payload["reason"] == "scope_probe_approved"

    async def test_an_amount_mismatch_is_a_security_incident_with_authority_frozen(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.card_transactions.transactions = (
            CardTransaction(
                auth_id="auth-9",
                merchant_id="legacybatch",
                amount_minor=9999,
                status=CardAuthStatus.SETTLED,
            ),
        )
        result = await harness.reconcile.execute(command(stores))
        assert result.branch is ReconcileBranch.SECURITY_INCIDENT
        assert not mission.mission_grant.is_active
        assert mission.org_grant.is_active
        case = stores.cases[attempt_id(stores)]
        assert case.reason == "settlement_mismatch"
        assert stores.credentials[PROPOSAL].state is CredentialState.LOCKED
        assert harness.cards.frozen == [(f"card:issue:{PROPOSAL}", f"freeze:{PROPOSAL}")]
        assert "security.incident" in stores.ledger_types(MISSION)
        assert stores.proposals[PROPOSAL].state is ProposalState.EXECUTING
        assert mission.purchase_pool.reserved_balance.amount_minor == 1200

    async def test_a_mismatch_with_an_already_revoked_grant_still_opens_the_case(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        mission.mission_grant.revoke(FIXED_INSTANT)
        harness.card_transactions.transactions = (
            CardTransaction(
                auth_id="auth-9",
                merchant_id="legacybatch",
                amount_minor=9999,
                status=CardAuthStatus.SETTLED,
            ),
        )
        result = await harness.reconcile.execute(command(stores))
        assert result.branch is ReconcileBranch.SECURITY_INCIDENT
        assert harness.publisher.published[-1].__class__.__name__ != "SpendGrantRevoked"


class TestMismatchAfterHold:
    async def test_a_mismatch_found_on_an_already_held_attempt_reuses_the_case(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        """First reconcile holds unknown; a later poll reports a mismatched settlement."""
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        await harness.reconcile.execute(command(stores))
        assert stores.attempts[attempt_id(stores)].status is AttemptStatus.SETTLEMENT_UNKNOWN
        harness.card_transactions.transactions = (
            CardTransaction(
                auth_id="auth-9",
                merchant_id="legacybatch",
                amount_minor=9999,
                status=CardAuthStatus.SETTLED,
            ),
        )
        result = await harness.reconcile.execute(command(stores))
        assert result.branch is ReconcileBranch.SECURITY_INCIDENT
        case = stores.cases[attempt_id(stores)]
        assert case.reason == "settlement_unknown"
        assert stores.attempts[attempt_id(stores)].status is AttemptStatus.SETTLEMENT_UNKNOWN
        assert stores.credentials[PROPOSAL].state is CredentialState.LOCKED
        assert not mission.mission_grant.is_active
