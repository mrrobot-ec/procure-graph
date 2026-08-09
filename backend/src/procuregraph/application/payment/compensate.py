"""compensate: PROVEN failure only — release the reservation and retire the card.

Never runs on unknown settlements (reconcile_rail_status holds those instead).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import cast
from uuid import UUID, uuid4

from procuregraph.application.payment.card_reference import issuer_card_ref
from procuregraph.application.payment.digests import request_digest
from procuregraph.application.payment.operation_leases import acquire_operation, lease_deadline
from procuregraph.application.ports.card_lifecycle import CardLifecyclePort
from procuregraph.application.ports.card_rollback import (
    CardRollbackPort,
    CardRollbackQuery,
    CardRollbackRequest,
    CardRollbackResult,
    CardRollbackState,
)
from procuregraph.application.ports.event_publisher import EventPublisher
from procuregraph.application.ports.payment_transactions import (
    SettlementTransaction,
    SettlementTransactionFactory,
)
from procuregraph.application.ports.rail_operations import (
    RailOperation,
    RailOperationStatus,
    RailOperationType,
)
from procuregraph.domain.budget.events import FundsReleased
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.payment.attempt import AttemptStatus
from procuregraph.domain.payment.credential import CredentialState
from procuregraph.domain.payment.events import PaymentCompensated
from procuregraph.domain.payment.proposal import PaymentProposal
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.payment.states import ProposalState
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.id_generator import IdGenerator
from procuregraph.domain.shared.ids import AttemptId, MissionId
from procuregraph.domain.shared.money import Money


@dataclass(frozen=True)
class CompensateCommand:
    mission_id: MissionId
    attempt_id: AttemptId
    reason: str


@dataclass(frozen=True)
class CompensateResult:
    compensated: bool
    replayed: bool = False


class UnprovenCardRollbackError(RuntimeError):
    """Local funds stay reserved until the issuer proves rollback/no effect."""


@dataclass(frozen=True)
class Compensate:
    """Release exactly once; the reservation returns to available, the card dies."""

    uow: SettlementTransactionFactory
    cards: CardLifecyclePort
    ids: IdGenerator
    clock: Clock
    publisher: EventPublisher
    rollbacks: CardRollbackPort
    owner_factory: Callable[[], UUID] = uuid4

    async def execute(self, command: CompensateCommand) -> CompensateResult:
        owner = self.owner_factory()
        if await self._already_compensated(command):
            await self._resume_retirement(command, owner)
            return CompensateResult(compensated=True, replayed=True)
        await self._prove_or_execute_rollback(command, owner)
        card_ref: str | None = None
        async with self.uow() as uow:
            # Global lock order (design/02 §7): grant → proposal → accounts →
            # attempt/credential. The proposal id is resolved without a lock.
            proposal_id = (await uow.attempts.get(command.attempt_id)).proposal_id
            reservation = await uow.grants.reservation_for_proposal(proposal_id)
            proposal = await uow.proposals.get_for_update(proposal_id)
            if proposal.state is ProposalState.COMPENSATED:
                return CompensateResult(compensated=True, replayed=True)
            pool = await uow.pools.get_for_update(proposal.pool_id)
            attempt = await uow.attempts.get_for_update(command.attempt_id)
            if attempt.status is not AttemptStatus.FAILED:
                attempt.fail()
            entry = pool.release(proposal.amount, f"release:{proposal.id}", proposal.id)
            await uow.pools.record_journal(entry)
            if reservation is not None:
                reservation.release()
            credential = await uow.credentials.for_proposal(proposal.id)
            card_ref = await issuer_card_ref(uow, proposal.rail, proposal.id)
            retire_op: RailOperation | None = None
            if credential is not None and card_ref is not None:
                retire_op = await self._claim_retire(uow, command, proposal, card_ref)
            if proposal.state is ProposalState.EXECUTING:
                proposal.fail()
            proposal.compensate()
            await uow.ledger_head.append(
                command.mission_id,
                EventDraft(
                    event_type="payment.compensated",
                    occurred_at=self.clock.now(),
                    payment_id=proposal.id,
                    payload={
                        "attempt_id": str(attempt.id),
                        "reason": command.reason,
                        "released_minor": proposal.amount.amount_minor,
                    },
                ),
            )
            await uow.ledger_head.append(
                command.mission_id,
                EventDraft(
                    event_type="pool.released",
                    occurred_at=self.clock.now(),
                    payment_id=proposal.id,
                    payload={
                        "pool_key": str(pool.kind),
                        "amount_minor": proposal.amount.amount_minor,
                    },
                ),
            )
            await uow.commit()
        await self.publisher.publish(
            (
                FundsReleased(command.mission_id, proposal.pool_id, proposal.id, proposal.amount),
                PaymentCompensated(command.mission_id, proposal.id),
            )
        )
        if retire_op is not None and card_ref is not None:
            await self._retire(retire_op, card_ref, command)
        return CompensateResult(compensated=True)

    async def _prove_or_execute_rollback(self, command: CompensateCommand, owner: UUID) -> None:
        async with self.uow() as uow:
            attempt = await uow.attempts.get(command.attempt_id)
            proposal = await uow.proposals.get(attempt.proposal_id)
            if proposal is None or proposal.rail is not Rail.RAIN_CARD:
                return
            card_ref = await issuer_card_ref(uow, proposal.rail, proposal.id)
            if card_ref is None or proposal.offer_id is None:
                raise UnprovenCardRollbackError("card rollback lacks persisted card or offer")
            offer = await uow.offers.get(proposal.offer_id)
            submission = await uow.rail_operations.by_key(
                proposal.rail,
                RailOperationType.SUBMIT_PAYMENT,
                attempt.idempotency_key,
            )
        query = CardRollbackQuery(
            card_ref=card_ref,
            transaction_id=submission.external_ref if submission is not None else None,
            merchant_id=offer.merchant_id,
            amount=proposal.amount,
        )
        inspected = await self.rollbacks.inspect(query)
        if inspected.state in {
            CardRollbackState.NOT_FOUND,
            CardRollbackState.DECLINED,
            CardRollbackState.REVERSED,
            CardRollbackState.REFUNDED,
        }:
            await self._finalize_prior_rollback(proposal, inspected)
            return
        operation_type, target = self._rollback_action(inspected)
        transaction_id = inspected.transaction_id
        if transaction_id is None:
            raise UnprovenCardRollbackError("card rollback transaction is ambiguous")
        keyed_query = CardRollbackQuery(
            card_ref=query.card_ref,
            transaction_id=transaction_id,
            merchant_id=query.merchant_id,
            amount=query.amount,
        )
        operation = await self._claim_rollback(
            command,
            proposal,
            operation_type,
            keyed_query,
            owner,
        )
        request = CardRollbackRequest(keyed_query, operation.idempotency_key)
        outcome = (
            await self.rollbacks.reverse(request)
            if operation_type is RailOperationType.REVERSE_PAYMENT
            else await self.rollbacks.refund(request)
        )
        if outcome.state is not target:
            async with self.uow() as uow:
                await uow.rail_operations.mark_unknown(operation.id, "rollback_unverified")
                await uow.commit()
            raise UnprovenCardRollbackError(
                f"card rollback remains unverified: {outcome.state.value}"
            )
        async with self.uow() as uow:
            await uow.rail_operations.complete(
                operation.id,
                outcome.transaction_id,
                outcome.provider_response,
            )
            await uow.commit()

    @staticmethod
    def _rollback_action(
        inspected: CardRollbackResult,
    ) -> tuple[RailOperationType, CardRollbackState]:
        if inspected.state is CardRollbackState.PENDING:
            return RailOperationType.REVERSE_PAYMENT, CardRollbackState.REVERSED
        if inspected.state is CardRollbackState.SETTLED:
            return RailOperationType.REFUND_PAYMENT, CardRollbackState.REFUNDED
        raise UnprovenCardRollbackError(
            f"card rollback state is not actionable: {inspected.state.value}"
        )

    async def _claim_rollback(
        self,
        command: CompensateCommand,
        proposal: PaymentProposal,
        operation_type: RailOperationType,
        query: CardRollbackQuery,
        owner: UUID,
    ) -> RailOperation:
        key = f"{operation_type.value}:{proposal.id}"
        async with self.uow() as uow:
            await uow.proposals.get_for_update(proposal.id)
            existing = await uow.rail_operations.by_key(proposal.rail, operation_type, key)
            if existing is not None:
                if existing.status is RailOperationStatus.SUCCEEDED:
                    return existing
                if not await acquire_operation(
                    uow.rail_operations, existing, owner, self.clock.now()
                ):
                    raise UnprovenCardRollbackError("card rollback is already in progress")
                await uow.commit()
                return existing
            operation = RailOperation(
                id=self.ids.new_id(),
                rail=proposal.rail,
                operation_type=operation_type,
                proposal_id=proposal.id,
                attempt_id=command.attempt_id,
                idempotency_key=key,
                request_digest=request_digest(
                    {
                        "card_ref": query.card_ref,
                        "transaction_id": query.transaction_id,
                        "merchant_id": query.merchant_id,
                        "amount_minor": query.amount.amount_minor,
                        "currency": query.amount.currency,
                    }
                ),
                owner=owner,
                lease_expires_at=lease_deadline(self.clock.now()),
                recovery_payload={
                    "outcome": "rollback",
                    "mission_id": str(command.mission_id),
                    "attempt_id": str(command.attempt_id),
                    "reason": command.reason,
                    "card_ref": query.card_ref,
                    "transaction_id": query.transaction_id,
                    "merchant_id": query.merchant_id,
                    "amount_minor": query.amount.amount_minor,
                    "currency": query.amount.currency,
                },
            )
            await uow.rail_operations.add(operation)
            await uow.commit()
            return operation

    async def _finalize_prior_rollback(
        self, proposal: PaymentProposal, inspected: CardRollbackResult
    ) -> None:
        operation_type = {
            CardRollbackState.REVERSED: RailOperationType.REVERSE_PAYMENT,
            CardRollbackState.REFUNDED: RailOperationType.REFUND_PAYMENT,
        }.get(inspected.state)
        if operation_type is None:
            return
        async with self.uow() as uow:
            operation = await uow.rail_operations.by_key(
                proposal.rail,
                operation_type,
                f"{operation_type.value}:{proposal.id}",
            )
            if operation is not None and operation.status is not RailOperationStatus.SUCCEEDED:
                await uow.rail_operations.complete(operation.id, inspected.transaction_id)
                await uow.commit()

    async def recover(self, operation: RailOperation, owner: UUID) -> bool:
        """Recover a worker-owned compensation retirement idempotently."""
        if operation.status not in {
            RailOperationStatus.IN_PROGRESS,
            RailOperationStatus.PREPARED,
        }:
            return False
        payload = self._retire_payload(operation)
        if payload["outcome"] != "compensated":
            return False
        async with self.uow() as uow:
            if not await acquire_operation(uow.rail_operations, operation, owner, self.clock.now()):
                return False
            await uow.commit()
        await self._retire(
            operation,
            payload["card_ref"],
            CompensateCommand(
                MissionId(UUID(payload["mission_id"])),
                AttemptId(UUID(payload["attempt_id"])),
                payload["reason"],
            ),
        )
        return True

    async def recover_rollback(self, operation: RailOperation, owner: UUID) -> bool:
        """Replay an explicitly typed rollback, verify it, then release locally."""
        if operation.operation_type not in {
            RailOperationType.REVERSE_PAYMENT,
            RailOperationType.REFUND_PAYMENT,
        } or operation.status not in {
            RailOperationStatus.IN_PROGRESS,
            RailOperationStatus.PREPARED,
            RailOperationStatus.UNKNOWN,
        }:
            return False
        async with self.uow() as uow:
            if not await acquire_operation(uow.rail_operations, operation, owner, self.clock.now()):
                return False
            await uow.commit()
        payload = self._rollback_payload(operation)
        query = CardRollbackQuery(
            card_ref=cast(str, payload["card_ref"]),
            transaction_id=cast(str | None, payload["transaction_id"]),
            merchant_id=cast(str, payload["merchant_id"]),
            amount=Money(cast(int, payload["amount_minor"]), cast(str, payload["currency"])),
        )
        request = CardRollbackRequest(query, operation.idempotency_key)
        outcome = (
            await self.rollbacks.reverse(request)
            if operation.operation_type is RailOperationType.REVERSE_PAYMENT
            else await self.rollbacks.refund(request)
        )
        target = (
            CardRollbackState.REVERSED
            if operation.operation_type is RailOperationType.REVERSE_PAYMENT
            else CardRollbackState.REFUNDED
        )
        if outcome.state is not target:
            async with self.uow() as uow:
                await uow.rail_operations.mark_unknown(operation.id, "rollback_unverified")
                await uow.commit()
            return True
        async with self.uow() as uow:
            await uow.rail_operations.complete(
                operation.id, outcome.transaction_id, outcome.provider_response
            )
            await uow.commit()
        await self.execute(
            CompensateCommand(
                MissionId(UUID(cast(str, payload["mission_id"]))),
                AttemptId(UUID(cast(str, payload["attempt_id"]))),
                cast(str, payload["reason"]),
            )
        )
        return True

    async def _already_compensated(self, command: CompensateCommand) -> bool:
        async with self.uow() as uow:
            attempt = await uow.attempts.get(command.attempt_id)
            proposal = await uow.proposals.get(attempt.proposal_id)
            return proposal is not None and proposal.state is ProposalState.COMPENSATED

    async def _resume_retirement(self, command: CompensateCommand, owner: UUID) -> None:
        async with self.uow() as uow:
            attempt = await uow.attempts.get(command.attempt_id)
            proposal = await uow.proposals.get(attempt.proposal_id)
            if proposal is None:
                return
            operation = await uow.rail_operations.by_key(
                proposal.rail, RailOperationType.RETIRE_CARD, f"retire:{proposal.id}"
            )
            if operation is None or not await acquire_operation(
                uow.rail_operations, operation, owner, self.clock.now()
            ):
                return
            await uow.commit()
        await self._retire(operation, self._retire_payload(operation)["card_ref"], command)

    async def _claim_retire(
        self,
        uow: SettlementTransaction,
        command: CompensateCommand,
        proposal: PaymentProposal,
        card_ref: str,
    ) -> RailOperation:
        owner = self.owner_factory()
        operation = RailOperation(
            id=self.ids.new_id(),
            rail=proposal.rail,
            operation_type=RailOperationType.RETIRE_CARD,
            proposal_id=proposal.id,
            attempt_id=command.attempt_id,
            idempotency_key=f"retire:{proposal.id}",
            request_digest=request_digest({"card_ref": card_ref}),
            owner=owner,
            lease_expires_at=lease_deadline(self.clock.now()),
            recovery_payload={
                "outcome": "compensated",
                "mission_id": str(command.mission_id),
                "attempt_id": str(command.attempt_id),
                "card_ref": card_ref,
                "reason": command.reason,
            },
        )
        await uow.rail_operations.add(operation)
        return operation

    async def _retire(
        self, operation: RailOperation, card_ref: str, command: CompensateCommand
    ) -> None:
        if await self.cards.card_state(card_ref) is not CredentialState.RETIRED:
            await self.cards.retire_card(card_ref, operation.idempotency_key)
        async with self.uow() as uow:
            attempt = await uow.attempts.get_for_update(command.attempt_id)
            credential = await uow.credentials.for_proposal(attempt.proposal_id)
            if credential is not None and credential.state is not CredentialState.RETIRED:
                credential.retire()
            await uow.rail_operations.complete(operation.id, card_ref)
            await uow.commit()

    @staticmethod
    def _retire_payload(operation: RailOperation) -> dict[str, str]:
        payload = operation.recovery_payload
        if payload is None:
            raise RuntimeError(f"retire operation {operation.id} has no recovery payload")
        return {
            "outcome": cast(str, payload["outcome"]),
            "mission_id": cast(str, payload["mission_id"]),
            "attempt_id": cast(str, payload["attempt_id"]),
            "card_ref": cast(str, payload["card_ref"]),
            "reason": cast(str, payload["reason"]),
        }

    @staticmethod
    def _rollback_payload(operation: RailOperation) -> dict[str, object]:
        payload = operation.recovery_payload
        if payload is None:
            raise RuntimeError(f"rollback operation {operation.id} has no recovery payload")
        return {
            "mission_id": cast(str, payload["mission_id"]),
            "attempt_id": cast(str, payload["attempt_id"]),
            "reason": cast(str, payload["reason"]),
            "card_ref": cast(str, payload["card_ref"]),
            "transaction_id": cast(str | None, payload["transaction_id"]),
            "merchant_id": cast(str, payload["merchant_id"]),
            "amount_minor": cast(int, payload["amount_minor"]),
            "currency": cast(str, payload["currency"]),
        }
