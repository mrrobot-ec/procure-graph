"""compensate: proven failure releases the reservation and retires the card."""

from datetime import timedelta
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from procuregraph.application.payment.compensate import (
    CompensateCommand,
    UnprovenCardRollbackError,
)
from procuregraph.application.ports.card_rollback import (
    CardRollbackQuery,
    CardRollbackResult,
    CardRollbackState,
)
from procuregraph.application.ports.records import (
    RailOperationStatus,
    RailOperationType,
    ReservationStatus,
)
from procuregraph.domain.budget.postings import JournalReason
from procuregraph.domain.payment.attempt import AttemptStatus
from procuregraph.domain.payment.credential import CredentialState
from procuregraph.domain.payment.states import ProposalState
from procuregraph.domain.shared.ids import AttemptId
from procuregraph.domain.shared.money import Money
from tests.unit.application.conftest import MISSION, SeededMission
from tests.unit.application.fakes import FIXED_INSTANT, Stores
from tests.unit.application.payment.conftest import (
    PROPOSAL,
    executing_rain_payment,
    make_harness,
)


def attempt_id(stores: Stores) -> AttemptId:
    (attempt,) = stores.attempts.values()
    return attempt.id


def command(stores: Stores) -> CompensateCommand:
    return CompensateCommand(
        mission_id=MISSION, attempt_id=attempt_id(stores), reason="rail_reported_failure"
    )


class TestCompensate:
    async def test_a_proven_failure_releases_everything_exactly_once(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        result = await harness.compensate.execute(command(stores))
        assert result.compensated
        assert stores.attempts[attempt_id(stores)].status is AttemptStatus.FAILED
        assert stores.proposals[PROPOSAL].state is ProposalState.COMPENSATED
        assert mission.purchase_pool.available_balance == Money(1800, "USD")
        assert mission.purchase_pool.reserved_balance == Money(0, "USD")
        releases = [e for e in stores.journals if e.reason is JournalReason.RELEASE]
        assert len(releases) == 1
        (reservation,) = stores.reservations
        assert reservation.status is ReservationStatus.RELEASED
        assert stores.credentials[PROPOSAL].state is CredentialState.RETIRED
        assert "payment.compensated" in stores.ledger_types(MISSION)

    async def test_an_already_failed_attempt_still_compensates(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        stores.attempts[attempt_id(stores)].fail()
        result = await harness.compensate.execute(command(stores))
        assert result.compensated
        assert stores.proposals[PROPOSAL].state is ProposalState.COMPENSATED

    async def test_replaying_a_compensation_is_a_no_op(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        await harness.compensate.execute(command(stores))
        journals_before = len(stores.journals)
        result = await harness.compensate.execute(command(stores))
        assert result.replayed
        assert len(stores.journals) == journals_before


class TestResilienceBranches:
    async def test_pending_authorization_is_reversed_before_local_release(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.card_rollback.state = CardRollbackState.PENDING
        harness.card_rollback.transaction_id = "auth-1"

        await harness.compensate.execute(command(stores))

        assert len(harness.card_rollback.reversals) == 1
        reverse = next(
            operation
            for operation in stores.rail_operations
            if operation.operation_type is RailOperationType.REVERSE_PAYMENT
        )
        assert reverse.status is RailOperationStatus.SUCCEEDED
        assert reverse.response_redacted == {"verified": True}
        assert stores.proposals[PROPOSAL].state is ProposalState.COMPENSATED

    async def test_ambiguous_or_unactionable_rollback_never_releases_funds(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.card_rollback.state = CardRollbackState.PENDING
        harness.card_rollback.transaction_id = None
        with pytest.raises(UnprovenCardRollbackError, match="ambiguous"):
            await harness.compensate.execute(command(stores))
        assert mission.purchase_pool.reserved_balance == Money(1200, "USD")

        harness.card_rollback.state = CardRollbackState.UNKNOWN
        with pytest.raises(UnprovenCardRollbackError, match="not actionable"):
            await harness.compensate.execute(command(stores))
        assert mission.purchase_pool.reserved_balance == Money(1200, "USD")

    async def test_unverified_reverse_is_marked_unknown_and_holds_money(
        self, stores: Stores, mission: SeededMission, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.card_rollback.state = CardRollbackState.PENDING
        harness.card_rollback.transaction_id = "auth-1"
        monkeypatch.setattr(
            harness.card_rollback,
            "reverse",
            AsyncMock(return_value=CardRollbackResult(CardRollbackState.UNKNOWN, "auth-1")),
        )

        with pytest.raises(UnprovenCardRollbackError, match="unverified"):
            await harness.compensate.execute(command(stores))

        reverse = next(
            operation
            for operation in stores.rail_operations
            if operation.operation_type is RailOperationType.REVERSE_PAYMENT
        )
        assert reverse.status is RailOperationStatus.UNKNOWN
        assert stores.proposals[PROPOSAL].state is ProposalState.EXECUTING
        assert mission.purchase_pool.reserved_balance == Money(1200, "USD")

    async def test_missing_card_or_offer_evidence_fails_closed(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        stores.rail_operations = [
            operation
            for operation in stores.rail_operations
            if operation.operation_type is not RailOperationType.ISSUE_CARD
        ]
        with pytest.raises(UnprovenCardRollbackError, match="lacks persisted"):
            await harness.compensate.execute(command(stores))
        assert mission.purchase_pool.reserved_balance == Money(1200, "USD")

    async def test_missing_offer_evidence_fails_closed_even_with_a_durable_card(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        stores.proposals[PROPOSAL].offer_id = None
        with pytest.raises(UnprovenCardRollbackError, match="lacks persisted"):
            await harness.compensate.execute(command(stores))
        assert mission.purchase_pool.reserved_balance == Money(1200, "USD")

    async def test_missing_credential_skips_retirement_after_proven_no_effect(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        stores.credentials.clear()

        result = await harness.compensate.execute(command(stores))

        assert result.compensated
        assert harness.cards.retired == []

    async def test_refund_timeout_keeps_local_funds_reserved_until_verified_recovery(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.card_rollback.state = CardRollbackState.SETTLED
        harness.card_rollback.transaction_id = "auth-settled"
        harness.card_rollback.on_refund = lambda: (_ for _ in ()).throw(
            TimeoutError("refund timeout")
        )

        with pytest.raises(TimeoutError, match="refund timeout"):
            await harness.compensate.execute(command(stores))

        assert stores.proposals[PROPOSAL].state is ProposalState.EXECUTING
        assert mission.purchase_pool.reserved_balance == Money(1200, "USD")
        (reservation,) = stores.reservations
        assert reservation.status is ReservationStatus.RESERVED
        refund = next(
            operation
            for operation in stores.rail_operations
            if operation.operation_type is RailOperationType.REFUND_PAYMENT
        )
        assert refund.status.value == "in_progress"
        assert len(harness.card_rollback.refunds) == 1

        refund.lease_expires_at = FIXED_INSTANT - timedelta(seconds=1)
        harness.card_rollback.on_refund = None
        assert await harness.compensate.recover_rollback(refund, UUID(int=42))
        assert stores.proposals[PROPOSAL].state is ProposalState.COMPENSATED
        assert mission.purchase_pool.reserved_balance == Money(0, "USD")
        assert len(harness.card_rollback.refunds) == 2

    async def test_provider_proof_finalizes_a_stranded_reverse_before_release(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.card_rollback.state = CardRollbackState.PENDING
        harness.card_rollback.transaction_id = "auth-1"

        def reverse_then_crash() -> None:
            harness.card_rollback.state = CardRollbackState.REVERSED
            raise TimeoutError("response lost")

        harness.card_rollback.on_reverse = reverse_then_crash
        with pytest.raises(TimeoutError, match="response lost"):
            await harness.compensate.execute(command(stores))
        harness.card_rollback.on_reverse = None

        await harness.compensate.execute(command(stores))

        reverse = next(
            operation
            for operation in stores.rail_operations
            if operation.operation_type is RailOperationType.REVERSE_PAYMENT
        )
        assert reverse.status is RailOperationStatus.SUCCEEDED
        assert stores.proposals[PROPOSAL].state is ProposalState.COMPENSATED

    async def test_existing_rollback_claims_are_reused_or_refused_by_lease(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.card_rollback.state = CardRollbackState.PENDING
        harness.card_rollback.transaction_id = "auth-1"
        harness.card_rollback.on_reverse = lambda: (_ for _ in ()).throw(
            TimeoutError("response lost")
        )
        with pytest.raises(TimeoutError):
            await harness.compensate.execute(command(stores))
        with pytest.raises(UnprovenCardRollbackError, match="already in progress"):
            await harness.compensate.execute(command(stores))

        reverse = next(
            operation
            for operation in stores.rail_operations
            if operation.operation_type is RailOperationType.REVERSE_PAYMENT
        )
        reverse.lease_expires_at = FIXED_INSTANT - timedelta(seconds=1)
        harness.card_rollback.on_reverse = None
        await harness.compensate.execute(command(stores))
        assert reverse.status is RailOperationStatus.SUCCEEDED

        proposal = stores.proposals[PROPOSAL]
        query = CardRollbackQuery(
            "card:issue:" + str(PROPOSAL), "auth-1", "legacybatch", proposal.amount
        )
        assert (
            await harness.compensate._claim_rollback(
                command(stores),
                proposal,
                RailOperationType.REVERSE_PAYMENT,
                query,
                UUID(int=42),
            )
            is reverse
        )

    async def test_rollback_recovery_rejects_wrong_type_live_lease_and_unverified_result(
        self, stores: Stores, mission: SeededMission, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.card_rollback.state = CardRollbackState.SETTLED
        harness.card_rollback.transaction_id = "auth-settled"
        harness.card_rollback.on_refund = lambda: (_ for _ in ()).throw(TimeoutError("timeout"))
        with pytest.raises(TimeoutError):
            await harness.compensate.execute(command(stores))
        refund = next(
            operation
            for operation in stores.rail_operations
            if operation.operation_type is RailOperationType.REFUND_PAYMENT
        )
        assert not await harness.compensate.recover_rollback(refund, UUID(int=42))

        original_type = refund.operation_type
        refund.operation_type = RailOperationType.SUBMIT_PAYMENT
        assert not await harness.compensate.recover_rollback(refund, UUID(int=42))
        refund.operation_type = original_type
        refund.lease_expires_at = FIXED_INSTANT - timedelta(seconds=1)
        monkeypatch.setattr(
            harness.card_rollback,
            "refund",
            AsyncMock(return_value=CardRollbackResult(CardRollbackState.UNKNOWN, "auth-settled")),
        )
        assert await harness.compensate.recover_rollback(refund, UUID(int=42))
        assert refund.status is RailOperationStatus.UNKNOWN
        assert mission.purchase_pool.reserved_balance == Money(1200, "USD")

        refund.recovery_payload = None
        with pytest.raises(RuntimeError, match="no recovery payload"):
            harness.compensate._rollback_payload(refund)

    async def test_locked_recheck_observes_a_concurrent_compensation(
        self, stores: Stores, mission: SeededMission, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        replay_command = command(stores)
        await harness.compensate.execute(replay_command)
        monkeypatch.setattr(
            type(harness.compensate), "_already_compensated", AsyncMock(return_value=False)
        )

        assert (await harness.compensate.execute(replay_command)).replayed

    async def test_recovery_worker_resumes_compensation_retirement(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.cards.on_state = lambda: (_ for _ in ()).throw(RuntimeError("crash"))
        with pytest.raises(RuntimeError, match="crash"):
            await harness.compensate.execute(command(stores))
        operation = stores.rail_operations[-1]
        operation.lease_expires_at = FIXED_INSTANT - timedelta(seconds=1)
        harness.cards.on_state = None

        assert await harness.compensate.recover(operation, UUID(int=42))
        assert operation.status.value == "succeeded"

    async def test_recovery_refuses_terminal_or_non_compensation_retirement(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        await harness.compensate.execute(command(stores))
        operation = stores.rail_operations[-1]
        assert not await harness.compensate.recover(operation, UUID(int=42))
        operation.status = type(operation.status).IN_PROGRESS
        operation.recovery_payload = {**(operation.recovery_payload or {}), "outcome": "confirmed"}
        assert not await harness.compensate.recover(operation, UUID(int=42))

    async def test_recovery_refuses_a_live_foreign_retirement_lease(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        await harness.compensate.execute(command(stores))
        operation = stores.rail_operations[-1]
        operation.status = type(operation.status).IN_PROGRESS
        operation.owner = UUID(int=7)
        operation.lease_expires_at = FIXED_INSTANT + timedelta(seconds=1)
        assert not await harness.compensate.recover(operation, UUID(int=42))

    async def test_compensated_replay_tolerates_a_deleted_proposal(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        replay_command = command(stores)
        await harness.compensate.execute(replay_command)
        stores.proposals.clear()
        assert not await harness.compensate._already_compensated(replay_command)
        await harness.compensate._resume_retirement(replay_command, UUID(int=42))

    async def test_retirement_without_recovery_payload_is_rejected(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        await harness.compensate.execute(command(stores))
        operation = stores.rail_operations[-1]
        operation.recovery_payload = None
        with pytest.raises(RuntimeError, match="no recovery payload"):
            harness.compensate._retire_payload(operation)

    async def test_compensated_attempt_with_stranded_retirement_resumes_after_expiry(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.cards.on_state = lambda: (_ for _ in ()).throw(RuntimeError("crash"))
        with pytest.raises(RuntimeError, match="crash"):
            await harness.compensate.execute(command(stores))
        operation = next(
            item for item in stores.rail_operations if item.operation_type.value == "retire_card"
        )
        operation.lease_expires_at = FIXED_INSTANT - timedelta(seconds=1)
        harness.cards.on_state = None

        replay = await harness.compensate.execute(command(stores))

        assert replay.replayed
        assert len(harness.cards.retired) == 1
        assert operation.status.value == "succeeded"

    async def test_compensation_crash_after_remote_retire_does_not_call_it_twice(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.cards.on_retire = lambda: (_ for _ in ()).throw(RuntimeError("crash"))
        with pytest.raises(RuntimeError, match="crash"):
            await harness.compensate.execute(command(stores))
        operation = next(
            item for item in stores.rail_operations if item.operation_type.value == "retire_card"
        )
        operation.lease_expires_at = FIXED_INSTANT - timedelta(seconds=1)
        harness.cards.on_retire = None

        await harness.compensate.execute(command(stores))

        assert len(harness.cards.retired) == 1

    async def test_compensation_survives_a_missing_reservation_row(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        stores.reservations.clear()
        result = await harness.compensate.execute(command(stores))
        assert result.compensated

    async def test_a_proposal_already_failed_elsewhere_still_compensates(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        stores.proposals[PROPOSAL].fail()
        result = await harness.compensate.execute(command(stores))
        assert result.compensated
        assert stores.proposals[PROPOSAL].state is ProposalState.COMPENSATED

    async def test_a_credential_gone_at_retire_finalize_is_tolerated(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        """Crash-resume semantics: the retire claim may outlive the credential row."""
        harness = make_harness(stores)
        await executing_rain_payment(harness, mission)
        harness.cards.on_retire = stores.credentials.clear
        result = await harness.compensate.execute(command(stores))
        assert result.compensated
        assert harness.cards.retired
