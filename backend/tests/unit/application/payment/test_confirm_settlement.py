"""confirm_settlement: reserved→spent exactly once; the card is used then retired."""

from datetime import timedelta
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from procuregraph.application.payment.confirm_settlement import ConfirmSettlementCommand
from procuregraph.application.payment.execute_payment import ExecutePaymentCommand
from procuregraph.application.ports.records import RailOperationType, ReservationStatus
from procuregraph.domain.budget.postings import JournalReason
from procuregraph.domain.payment.attempt import AttemptStatus
from procuregraph.domain.payment.credential import CredentialState
from procuregraph.domain.payment.events import PaymentSettled
from procuregraph.domain.payment.states import ProposalState
from procuregraph.domain.shared.ids import AttemptId
from procuregraph.domain.shared.money import Money
from tests.unit.application.conftest import EXACTFLOW_OFFER, MISSION, SeededMission
from tests.unit.application.fakes import FIXED_INSTANT, Stores
from tests.unit.application.payment.conftest import (
    PROPOSAL,
    benign_command,
    executing_rain_payment,
    make_harness,
)


def attempt_id(stores: Stores) -> AttemptId:
    (attempt,) = stores.attempts.values()
    return attempt.id


class TestConfirm:
    async def test_settlement_commits_money_reservation_and_card_atomically(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        result = await harness.confirm.execute(
            ConfirmSettlementCommand(mission_id=MISSION, attempt_id=attempt_id(stores))
        )
        assert result.settled
        attempt = stores.attempts[attempt_id(stores)]
        assert attempt.status is AttemptStatus.CONFIRMED
        assert attempt.rail_ref == "auth-1"
        assert stores.proposals[PROPOSAL].state is ProposalState.SETTLED
        assert mission.purchase_pool.spent_balance == Money(1200, "USD")
        assert mission.purchase_pool.reserved_balance == Money(0, "USD")
        commits = [e for e in stores.journals if e.reason is JournalReason.COMMIT]
        assert len(commits) == 1
        (reservation,) = stores.reservations
        assert reservation.status is ReservationStatus.COMMITTED
        assert stores.credentials[PROPOSAL].state is CredentialState.RETIRED
        retire_ops = [
            op
            for op in stores.rail_operations
            if op.operation_type is RailOperationType.RETIRE_CARD
        ]
        assert len(retire_ops) == 1
        assert harness.cards.retired[0][1] == f"retire:{PROPOSAL}"
        assert "payment.settled" in stores.ledger_types(MISSION)
        assert any(isinstance(e, PaymentSettled) for e in harness.publisher.published)

    async def test_the_retire_claim_commits_before_the_lifecycle_call(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        stores.call_log.clear()
        await harness.confirm.execute(
            ConfirmSettlementCommand(mission_id=MISSION, attempt_id=attempt_id(stores))
        )
        assert stores.call_log.index("uow.commit") < stores.call_log.index("cards.retire_card")

    async def test_replaying_a_confirmed_settlement_is_a_no_op(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        command = ConfirmSettlementCommand(mission_id=MISSION, attempt_id=attempt_id(stores))
        await harness.confirm.execute(command)
        journals_before = len(stores.journals)
        result = await harness.confirm.execute(command)
        assert result.replayed
        assert len(stores.journals) == journals_before

    async def test_x402_settlement_has_no_card_to_retire(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        mission.add_proposal(PROPOSAL, amount_minor=1800, offer_id=EXACTFLOW_OFFER)
        stores.selected_offer[MISSION] = EXACTFLOW_OFFER
        await harness.authorize.execute(benign_command())
        await harness.execute.execute(
            ExecutePaymentCommand(
                mission_id=MISSION,
                proposal_id=PROPOSAL,
            )
        )
        await harness.confirm.execute(
            ConfirmSettlementCommand(mission_id=MISSION, attempt_id=attempt_id(stores))
        )
        assert harness.cards.retired == []
        assert stores.proposals[PROPOSAL].state is ProposalState.SETTLED


class TestResilienceBranches:
    async def test_confirmation_refuses_an_attempt_without_a_durable_rail_reference(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        submission = next(
            operation
            for operation in stores.rail_operations
            if operation.operation_type is RailOperationType.SUBMIT_PAYMENT
        )
        submission.external_ref = None

        with pytest.raises(RuntimeError, match="no durable settlement reference"):
            await harness.confirm.execute(ConfirmSettlementCommand(MISSION, attempt_id(stores)))

    async def test_locked_recheck_observes_a_concurrent_confirmation(
        self, stores: Stores, mission: SeededMission, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        replay_command = ConfirmSettlementCommand(MISSION, attempt_id(stores))
        stores.attempts[attempt_id(stores)].confirm("auth-1")
        monkeypatch.setattr(
            type(harness.confirm), "_already_confirmed", AsyncMock(return_value=False)
        )

        assert (await harness.confirm.execute(replay_command)).replayed

    async def test_recovery_worker_resumes_confirmed_retirement(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.cards.on_state = lambda: (_ for _ in ()).throw(RuntimeError("crash"))
        command = ConfirmSettlementCommand(MISSION, attempt_id(stores))
        with pytest.raises(RuntimeError, match="crash"):
            await harness.confirm.execute(command)
        operation = stores.rail_operations[-1]
        operation.lease_expires_at = FIXED_INSTANT - timedelta(seconds=1)
        harness.cards.on_state = None

        assert await harness.confirm.recover(operation, UUID(int=42))
        assert operation.status.value == "succeeded"

    async def test_recovery_refuses_terminal_or_non_confirmation_retirement(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        await harness.confirm.execute(ConfirmSettlementCommand(MISSION, attempt_id(stores)))
        operation = stores.rail_operations[-1]
        assert not await harness.confirm.recover(operation, UUID(int=42))
        operation.status = type(operation.status).IN_PROGRESS
        operation.recovery_payload = {
            **(operation.recovery_payload or {}),
            "outcome": "compensated",
        }
        assert not await harness.confirm.recover(operation, operation.owner or UUID(int=42))

    async def test_recovery_refuses_a_live_foreign_retirement_lease(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        await harness.confirm.execute(ConfirmSettlementCommand(MISSION, attempt_id(stores)))
        operation = stores.rail_operations[-1]
        operation.status = type(operation.status).IN_PROGRESS
        operation.owner = UUID(int=7)
        operation.lease_expires_at = FIXED_INSTANT + timedelta(seconds=1)
        assert not await harness.confirm.recover(operation, UUID(int=42))

    async def test_confirmed_replay_tolerates_a_deleted_proposal(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        command = ConfirmSettlementCommand(MISSION, attempt_id(stores))
        await harness.confirm.execute(command)
        stores.proposals.clear()
        assert (await harness.confirm.execute(command)).replayed

    async def test_retirement_without_recovery_payload_is_rejected(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        await harness.confirm.execute(ConfirmSettlementCommand(MISSION, attempt_id(stores)))
        operation = stores.rail_operations[-1]
        operation.recovery_payload = None
        with pytest.raises(RuntimeError, match="no recovery payload"):
            harness.confirm._retire_payload(operation)

    async def test_confirmed_attempt_with_a_crash_before_retire_resumes_after_lease_expiry(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.cards.on_state = lambda: (_ for _ in ()).throw(RuntimeError("crash"))
        command = ConfirmSettlementCommand(mission_id=MISSION, attempt_id=attempt_id(stores))
        with pytest.raises(RuntimeError, match="crash"):
            await harness.confirm.execute(command)
        operation = next(
            item
            for item in stores.rail_operations
            if item.operation_type is RailOperationType.RETIRE_CARD
        )
        operation.lease_expires_at = FIXED_INSTANT - timedelta(seconds=1)
        harness.cards.on_state = None

        replay = await harness.confirm.execute(command)

        assert replay.replayed
        assert harness.cards.retired == [(f"card:issue:{PROPOSAL}", f"retire:{PROPOSAL}")]
        assert operation.status.value == "succeeded"

    async def test_confirmed_attempt_with_a_crash_after_retire_queries_then_finalizes(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.cards.on_retire = lambda: (_ for _ in ()).throw(RuntimeError("crash"))
        command = ConfirmSettlementCommand(mission_id=MISSION, attempt_id=attempt_id(stores))
        with pytest.raises(RuntimeError, match="crash"):
            await harness.confirm.execute(command)
        operation = next(
            item
            for item in stores.rail_operations
            if item.operation_type is RailOperationType.RETIRE_CARD
        )
        operation.lease_expires_at = FIXED_INSTANT - timedelta(seconds=1)
        harness.cards.on_retire = None

        await harness.confirm.execute(command)

        assert len(harness.cards.retired) == 1
        assert stores.credentials[PROPOSAL].state is CredentialState.RETIRED

    async def test_confirmation_survives_a_missing_reservation_row(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        stores.reservations.clear()
        result = await harness.confirm.execute(
            ConfirmSettlementCommand(mission_id=MISSION, attempt_id=attempt_id(stores))
        )
        assert result.settled

    async def test_a_credential_gone_at_retire_finalize_is_tolerated(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        """Crash-resume semantics: the retire claim may outlive the credential row."""
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.cards.on_retire = stores.credentials.clear
        result = await harness.confirm.execute(
            ConfirmSettlementCommand(mission_id=MISSION, attempt_id=attempt_id(stores))
        )
        assert result.settled
        assert harness.cards.retired
