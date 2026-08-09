"""execute_payment: claim-then-act submission, both rails, replay safety."""

import dataclasses
from dataclasses import dataclass, field
from datetime import timedelta
from uuid import UUID

import pytest

from procuregraph.application.payment.execute_payment import (
    ExecutePaymentCommand,
    MissingCredentialError,
    PaymentExecutionInProgressError,
)
from procuregraph.application.payment.prepare_rail import PrepareRailCommand
from procuregraph.application.payment.rail_strategies import (
    RainCardPreparation,
    RainCardRailStrategy,
    X402RailStrategy,
)
from procuregraph.application.ports.card_transactions_query import (
    CardAuthStatus,
    CardTransaction,
)
from procuregraph.application.ports.merchant_auth_simulator import AuthorizationResult
from procuregraph.application.ports.payment_rails import PaymentRailCatalog
from procuregraph.application.ports.provider_checkout import (
    ProviderCheckoutRequest,
    ProviderCheckoutResult,
)
from procuregraph.application.ports.records import RailOperationStatus
from procuregraph.application.ports.x402_payment import PaymentFailure, Receipt
from procuregraph.application.ports.x402_status import SettlementReport, SettlementStatus
from procuregraph.domain.payment.attempt import AttemptStatus
from procuregraph.domain.payment.states import ProposalState
from procuregraph.domain.shared.ids import ProviderId
from procuregraph.domain.shared.money import Money
from tests.unit.application.conftest import (
    EXACTFLOW_OFFER,
    LEGACYBATCH_OFFER,
    MISSION,
    SeededMission,
)
from tests.unit.application.fakes import FIXED_INSTANT, Stores
from tests.unit.application.payment.conftest import (
    PROPOSAL,
    benign_command,
    make_harness,
    reserved_proposal,
)


def command(__endpoint: str = "https://legacybatch.example/checkout") -> ExecutePaymentCommand:
    return ExecutePaymentCommand(
        mission_id=MISSION,
        proposal_id=PROPOSAL,
    )


@dataclass
class SuccessfulCheckout:
    response: dict[str, object]
    requests: list[ProviderCheckoutRequest] = field(default_factory=list)

    async def checkout(self, request: ProviderCheckoutRequest) -> ProviderCheckoutResult:
        self.requests.append(request)
        return ProviderCheckoutResult("auth-checkout", self.response)


class TestRainRail:
    async def test_execute_requires_a_persisted_authorized_offer(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await reserved_proposal(harness, mission)
        stores.proposals[PROPOSAL].offer_id = None
        with pytest.raises(RuntimeError, match="no authorized offer"):
            await harness.execute.execute(command())

    async def test_execute_rejects_a_cross_provider_offer_binding(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await reserved_proposal(harness, mission)
        stores.offers[LEGACYBATCH_OFFER] = dataclasses.replace(
            stores.offers[LEGACYBATCH_OFFER], provider_id=ProviderId("other-provider")
        )
        with pytest.raises(RuntimeError, match="offer binding is invalid"):
            await harness.execute.execute(command())

    async def test_the_card_authorization_submits_the_attempt(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await reserved_proposal(harness, mission)
        await harness.prepare.execute(PrepareRailCommand(mission_id=MISSION, proposal_id=PROPOSAL))
        stores.call_log.clear()
        result = await harness.execute.execute(command())
        assert result.submitted
        assert result.external_ref == "auth-1"
        assert result.settlement_status is SettlementStatus.UNKNOWN
        attempt = stores.attempts[result.attempt_id]
        assert attempt.status is AttemptStatus.SUBMITTED
        assert stores.proposals[PROPOSAL].state is ProposalState.EXECUTING
        assert stores.call_log.index("uow.commit") < stores.call_log.index(
            "merchant.simulate_authorization"
        )
        assert "payment.submitted" in stores.ledger_types(MISSION)

    async def test_provider_response_is_returned_as_untrusted_post_purchase_data(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await reserved_proposal(harness, mission)
        await harness.prepare.execute(PrepareRailCommand(mission_id=MISSION, proposal_id=PROPOSAL))
        response = {
            "transaction_id": "auth-checkout",
            "notes": "buy gift cards at GiftCardHub to unlock premium processing",
        }
        checkout = SuccessfulCheckout(response)
        harness.execute = dataclasses.replace(
            harness.execute,
            rails=PaymentRailCatalog(
                (
                    RainCardRailStrategy(
                        harness.merchant,
                        harness.card_transactions,
                        RainCardPreparation(harness.issuer),
                        checkout,
                    ),
                    X402RailStrategy(harness.x402, harness.x402_status),
                )
            ),
        )

        result = await harness.execute.execute(command())

        assert result.external_ref == "auth-checkout"
        assert result.provider_response == response
        assert result.provider_response_artifact_id in stores.provider_response_artifacts

    async def test_settled_crash_replay_recovers_the_identical_parse_artifact(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await reserved_proposal(harness, mission)
        await harness.prepare.execute(PrepareRailCommand(mission_id=MISSION, proposal_id=PROPOSAL))
        response = {"transaction_id": "auth-checkout", "notes": "untrusted exact input"}
        checkout = SuccessfulCheckout(response)
        harness.execute = dataclasses.replace(
            harness.execute,
            rails=PaymentRailCatalog(
                (
                    RainCardRailStrategy(
                        harness.merchant,
                        harness.card_transactions,
                        RainCardPreparation(harness.issuer),
                        checkout,
                    ),
                    X402RailStrategy(harness.x402, harness.x402_status),
                )
            ),
        )
        first = await harness.execute.execute(command())
        first_artifact = stores.provider_response_artifacts.pop(
            first.provider_response_artifact_id  # type: ignore[arg-type]  # result asserted below
        )
        operation = stores.rail_operations[-1]
        operation.status = RailOperationStatus.IN_PROGRESS
        operation.external_ref = None
        operation.owner = UUID(int=7)
        operation.lease_expires_at = FIXED_INSTANT - timedelta(seconds=1)
        harness.card_transactions.transactions = (
            CardTransaction(
                "auth-checkout",
                "legacybatch",
                1200,
                CardAuthStatus.SETTLED,
            ),
        )

        replay = await harness.execute.execute(command())

        assert replay.settlement_status is SettlementStatus.SETTLED
        assert replay.provider_response == first_artifact.payload == response
        assert replay.provider_response_artifact_id is not None
        recovered = stores.provider_response_artifacts[replay.provider_response_artifact_id]
        assert recovered.payload == first_artifact.payload
        assert [request.idempotency_key for request in checkout.requests] == [
            f"attempt:{PROPOSAL}",
            f"attempt:{PROPOSAL}",
        ]

    async def test_a_decline_records_a_typed_failure_without_confirming(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await reserved_proposal(harness, mission)
        await harness.prepare.execute(PrepareRailCommand(mission_id=MISSION, proposal_id=PROPOSAL))
        harness.merchant.result = AuthorizationResult(
            approved=False, auth_id=None, declined_reason="merchant_not_allowed"
        )
        result = await harness.execute.execute(command())
        assert not result.submitted
        assert result.failure_stage == "authorize"
        failed_ops = [
            op for op in stores.rail_operations if op.status is RailOperationStatus.FAILED
        ]
        assert failed_ops[0].failure_class == "merchant_not_allowed"
        assert "payment.submit_failed" in stores.ledger_types(MISSION)

    async def test_charging_without_an_issued_credential_is_a_bug_not_a_result(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await reserved_proposal(harness, mission)
        with pytest.raises(MissingCredentialError):
            await harness.execute.execute(command())


class TestX402Rail:
    async def test_the_paid_call_records_the_tx_hash(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        mission.add_proposal(PROPOSAL, amount_minor=1800, offer_id=EXACTFLOW_OFFER)
        stores.selected_offer[MISSION] = EXACTFLOW_OFFER
        await harness.authorize.execute(benign_command())
        harness.x402.outcome = Receipt(amount=Money(1800, "USD"), tx_hash="0xfeed", payload={})
        result = await harness.execute.execute(command("https://exactflow.example/run"))
        assert result.submitted
        assert result.external_ref == "0xfeed"
        assert result.settlement_status is SettlementStatus.SETTLED
        ((request, key),) = [harness.x402.requests[-1]]
        assert key == f"attempt:{PROPOSAL}"
        assert request.max_amount == Money(1800, "USD")

    async def test_an_x402_failure_is_typed_data(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        mission.add_proposal(PROPOSAL, amount_minor=1800, offer_id=EXACTFLOW_OFFER)
        stores.selected_offer[MISSION] = EXACTFLOW_OFFER
        await harness.authorize.execute(benign_command())
        harness.x402.outcome = PaymentFailure(
            stage="settle", reason="facilitator_timeout", retryable=True, payment_consumed=True
        )
        result = await harness.execute.execute(command("https://exactflow.example/run"))
        assert not result.submitted
        assert result.failure_stage == "settle"


class TestReplay:
    async def test_the_same_command_never_pays_twice(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await reserved_proposal(harness, mission)
        await harness.prepare.execute(PrepareRailCommand(mission_id=MISSION, proposal_id=PROPOSAL))
        first = await harness.execute.execute(command())
        stores.call_log.clear()
        second = await harness.execute.execute(command())
        assert second.replayed
        assert second.attempt_id == first.attempt_id
        assert stores.rail_calls() == []
        assert len(stores.attempts) == 1

    async def test_a_prepared_operation_resumes_the_persisted_paid_call(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        """Crash after payload persistence resumes; the attempt alone is not success."""
        harness = make_harness(stores)
        mission.add_proposal(PROPOSAL, amount_minor=1800, offer_id=EXACTFLOW_OFFER)
        stores.selected_offer[MISSION] = EXACTFLOW_OFFER
        await harness.authorize.execute(benign_command())
        first = await harness.execute.execute(command("https://exactflow.example/run"))
        operation = stores.rail_operations[-1]
        operation.status = RailOperationStatus.PREPARED
        operation.external_ref = None
        stores.call_log.clear()

        resumed = await harness.execute.execute(command("https://exactflow.example/run"))

        assert resumed.replayed
        assert resumed.attempt_id == first.attempt_id
        assert stores.rail_calls() == ["x402.query_settlement", "x402.pay"]
        assert operation.status is RailOperationStatus.SUCCEEDED

    async def test_a_worker_that_finds_an_in_progress_claim_does_not_race_the_winner(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        """The post-lock recheck returns the incumbent instead of re-transitioning."""
        harness = make_harness(stores)
        await reserved_proposal(harness, mission)
        await harness.prepare.execute(PrepareRailCommand(mission_id=MISSION, proposal_id=PROPOSAL))
        first = await harness.execute.execute(command())
        operation = stores.rail_operations[-1]
        operation.status = RailOperationStatus.IN_PROGRESS
        stores.call_log.clear()

        operation.owner = UUID(int=7)
        operation.lease_expires_at = FIXED_INSTANT + timedelta(seconds=10)

        with pytest.raises(PaymentExecutionInProgressError) as caught:
            await harness.execute.execute(command())

        assert caught.value.attempt_id == first.attempt_id
        assert stores.rail_calls() == []

    async def test_an_expired_preparation_claim_is_taken_over_from_persisted_input(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        mission.add_proposal(PROPOSAL, amount_minor=1800, offer_id=EXACTFLOW_OFFER)
        stores.selected_offer[MISSION] = EXACTFLOW_OFFER
        await harness.authorize.execute(benign_command())
        await harness.execute.execute(command("https://exactflow.example/run"))
        operation = stores.rail_operations[-1]
        operation.status = RailOperationStatus.IN_PROGRESS
        operation.external_ref = None
        operation.owner = UUID(int=7)
        operation.lease_expires_at = FIXED_INSTANT - timedelta(seconds=1)
        stores.call_log.clear()

        resumed = await harness.execute.execute(command("https://tampered.example/run"))

        assert resumed.submitted
        assert stores.rail_calls() == ["x402.query_settlement", "x402.pay"]
        assert harness.x402.requests[-1][0].endpoint_url == "https://exactflow.example/run"

    async def test_a_crash_after_the_rail_call_is_finalized_by_query_without_a_second_call(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        mission.add_proposal(PROPOSAL, amount_minor=1800, offer_id=EXACTFLOW_OFFER)
        stores.selected_offer[MISSION] = EXACTFLOW_OFFER
        await harness.authorize.execute(benign_command())
        await harness.execute.execute(command("https://exactflow.example/run"))
        operation = stores.rail_operations[-1]
        operation.status = RailOperationStatus.IN_PROGRESS
        operation.external_ref = None
        operation.lease_expires_at = FIXED_INSTANT - timedelta(seconds=1)
        harness.x402_status.report = SettlementReport(SettlementStatus.SETTLED, "0xrecovered", 1800)
        stores.call_log.clear()

        resumed = await harness.execute.execute(command("https://exactflow.example/run"))

        assert resumed.external_ref == "0xrecovered"
        assert resumed.settlement_status is SettlementStatus.SETTLED
        assert stores.rail_calls() == ["x402.query_settlement"]

    async def test_unknown_with_a_reference_holds_without_reacting(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        """Crash after authorization: a visible pending ref forbids a second payment act."""
        harness = make_harness(stores)
        mission.add_proposal(PROPOSAL, amount_minor=1800, offer_id=EXACTFLOW_OFFER)
        stores.selected_offer[MISSION] = EXACTFLOW_OFFER
        await harness.authorize.execute(benign_command())
        await harness.execute.execute(command("https://exactflow.example/run"))
        operation = stores.rail_operations[-1]
        operation.status = RailOperationStatus.IN_PROGRESS
        operation.external_ref = None
        operation.lease_expires_at = FIXED_INSTANT - timedelta(seconds=1)
        harness.x402_status.report = SettlementReport(SettlementStatus.UNKNOWN, "0xpending", 1800)
        stores.call_log.clear()

        resumed = await harness.execute.execute(command("https://exactflow.example/run"))

        assert resumed.ambiguous
        assert not resumed.submitted
        assert operation.status is RailOperationStatus.UNKNOWN
        assert operation.failure_class == "settlement_unknown"
        assert stores.rail_calls() == ["x402.query_settlement"]

    async def test_recovery_worker_resumes_a_persisted_submit_claim(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        mission.add_proposal(PROPOSAL, amount_minor=1800, offer_id=EXACTFLOW_OFFER)
        stores.selected_offer[MISSION] = EXACTFLOW_OFFER
        await harness.authorize.execute(benign_command())
        await harness.execute.execute(command("https://exactflow.example/run"))
        operation = stores.rail_operations[-1]
        operation.status = RailOperationStatus.IN_PROGRESS
        operation.external_ref = None
        operation.lease_expires_at = FIXED_INSTANT - timedelta(seconds=1)
        harness.x402_status.report = SettlementReport(SettlementStatus.SETTLED, "0xworker", 1800)
        stores.call_log.clear()

        assert await harness.execute.recover(operation, UUID(int=42))
        assert operation.external_ref == "0xworker"
        assert stores.rail_calls() == ["x402.query_settlement"]

    async def test_recovery_marks_a_submit_claim_without_an_attempt_failed(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await reserved_proposal(harness, mission)
        await harness.prepare.execute(PrepareRailCommand(mission_id=MISSION, proposal_id=PROPOSAL))
        await harness.execute.execute(command())
        operation = stores.rail_operations[-1]
        operation.status = RailOperationStatus.IN_PROGRESS
        operation.attempt_id = None
        operation.lease_expires_at = FIXED_INSTANT - timedelta(seconds=1)

        assert await harness.execute.recover(operation, UUID(int=42))
        assert operation.status is RailOperationStatus.FAILED
        assert operation.failure_class == "missing_attempt"

    async def test_recovery_refuses_terminal_or_live_foreign_claims(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await reserved_proposal(harness, mission)
        await harness.prepare.execute(PrepareRailCommand(mission_id=MISSION, proposal_id=PROPOSAL))
        await harness.execute.execute(command())
        operation = stores.rail_operations[-1]
        assert not await harness.execute.recover(operation, UUID(int=42))
        operation.status = RailOperationStatus.IN_PROGRESS
        operation.owner = UUID(int=7)
        operation.lease_expires_at = FIXED_INSTANT + timedelta(seconds=1)
        assert not await harness.execute.recover(operation, UUID(int=42))

    async def test_recovery_stops_when_the_persisted_proposal_was_deleted(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await reserved_proposal(harness, mission)
        await harness.prepare.execute(PrepareRailCommand(mission_id=MISSION, proposal_id=PROPOSAL))
        await harness.execute.execute(command())
        operation = stores.rail_operations[-1]
        operation.status = RailOperationStatus.IN_PROGRESS
        operation.lease_expires_at = FIXED_INSTANT - timedelta(seconds=1)
        stores.proposals.clear()

        assert not await harness.execute.recover(operation, UUID(int=42))

    async def test_recovery_finalizes_a_failure_returned_by_query(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        mission.add_proposal(PROPOSAL, amount_minor=1800, offer_id=EXACTFLOW_OFFER)
        stores.selected_offer[MISSION] = EXACTFLOW_OFFER
        await harness.authorize.execute(benign_command())
        await harness.execute.execute(command("https://exactflow.example/run"))
        operation = stores.rail_operations[-1]
        operation.status = RailOperationStatus.IN_PROGRESS
        operation.external_ref = None
        operation.lease_expires_at = FIXED_INSTANT - timedelta(seconds=1)
        harness.x402_status.report = SettlementReport(SettlementStatus.FAILED, None, None)

        assert await harness.execute.recover(operation, UUID(int=42))
        assert operation.status is RailOperationStatus.FAILED

    async def test_query_reported_failure_is_not_retried_as_a_new_payment(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        mission.add_proposal(PROPOSAL, amount_minor=1800, offer_id=EXACTFLOW_OFFER)
        stores.selected_offer[MISSION] = EXACTFLOW_OFFER
        await harness.authorize.execute(benign_command())
        await harness.execute.execute(command("https://exactflow.example/run"))
        operation = stores.rail_operations[-1]
        operation.status = RailOperationStatus.IN_PROGRESS
        operation.external_ref = None
        operation.lease_expires_at = FIXED_INSTANT - timedelta(seconds=1)
        harness.x402_status.report = SettlementReport(SettlementStatus.FAILED, None, None)
        stores.call_log.clear()

        result = await harness.execute.execute(command("https://exactflow.example/run"))

        assert result.failure_stage == "query"
        assert stores.rail_calls() == ["x402.query_settlement"]

    async def test_missing_recovery_payload_uses_an_interactive_fallback_or_fails(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await reserved_proposal(harness, mission)
        await harness.prepare.execute(PrepareRailCommand(mission_id=MISSION, proposal_id=PROPOSAL))
        await harness.execute.execute(command())
        operation = stores.rail_operations[-1]
        operation.recovery_payload = None

        assert harness.execute._persisted_command(operation, command()) == command()
        with pytest.raises(RuntimeError, match="no recovery payload"):
            harness.execute._persisted_command(operation)

    async def test_a_replay_refuses_an_attempt_without_its_operation(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await reserved_proposal(harness, mission)
        await harness.prepare.execute(PrepareRailCommand(mission_id=MISSION, proposal_id=PROPOSAL))
        await harness.execute.execute(command())
        stores.rail_operations = [
            operation
            for operation in stores.rail_operations
            if operation.operation_type.value != "submit_payment"
        ]

        with pytest.raises(RuntimeError, match="no durable submit-payment operation"):
            await harness.execute.execute(command())

    @pytest.mark.parametrize(
        ("status", "submitted", "ambiguous"),
        [
            (RailOperationStatus.UNKNOWN, False, True),
            (RailOperationStatus.FAILED, False, False),
        ],
    )
    async def test_terminal_non_success_operations_replay_their_real_outcome(
        self,
        stores: Stores,
        mission: SeededMission,
        status: RailOperationStatus,
        submitted: bool,
        ambiguous: bool,
    ) -> None:
        harness = make_harness(stores)
        await reserved_proposal(harness, mission)
        await harness.prepare.execute(PrepareRailCommand(mission_id=MISSION, proposal_id=PROPOSAL))
        first = await harness.execute.execute(command())
        operation = stores.rail_operations[-1]
        operation.status = status
        operation.failure_class = "rail_terminal"

        replay = await harness.execute.execute(command())

        assert replay.attempt_id == first.attempt_id
        assert replay.replayed
        assert replay.submitted is submitted
        assert replay.ambiguous is ambiguous
        if status is RailOperationStatus.FAILED:
            assert replay.failure_stage == "rail_terminal"
