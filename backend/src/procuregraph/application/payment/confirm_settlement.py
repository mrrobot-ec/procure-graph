"""confirm_settlement: one transaction moves reserved→spent and retires the card.

Recipe 4 (design/02 §7): attempt confirmed + commit journal + reservation
committed + credential used, committed atomically; the external retire call
follows the claim-then-act protocol afterwards.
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
from procuregraph.application.ports.event_publisher import EventPublisher
from procuregraph.application.ports.payment_rails import PaymentRailCatalog
from procuregraph.application.ports.payment_transactions import (
    SettlementTransaction,
    SettlementTransactionFactory,
)
from procuregraph.application.ports.rail_operations import (
    RailOperation,
    RailOperationStatus,
    RailOperationType,
)
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.payment.attempt import AttemptStatus
from procuregraph.domain.payment.credential import CredentialState
from procuregraph.domain.payment.events import PaymentSettled
from procuregraph.domain.payment.proposal import PaymentProposal
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.id_generator import IdGenerator
from procuregraph.domain.shared.ids import AttemptId, MissionId


@dataclass(frozen=True)
class ConfirmSettlementCommand:
    mission_id: MissionId
    attempt_id: AttemptId
    explorer_url_template: str | None = None
    """Optional ``{tx}`` template; persisted rail facts supply the reference."""


@dataclass(frozen=True)
class ConfirmSettlementResult:
    settled: bool
    replayed: bool = False


@dataclass(frozen=True)
class ConfirmSettlement:
    """Reserved money becomes spent exactly once; `confirmed` never regresses."""

    uow: SettlementTransactionFactory
    cards: CardLifecyclePort
    rails: PaymentRailCatalog
    ids: IdGenerator
    clock: Clock
    publisher: EventPublisher
    owner_factory: Callable[[], UUID] = uuid4

    async def execute(self, command: ConfirmSettlementCommand) -> ConfirmSettlementResult:
        owner = self.owner_factory()
        if await self._already_confirmed(command):
            await self._resume_retirement(command, owner)
            return ConfirmSettlementResult(settled=True, replayed=True)
        card_ref: str | None = None
        async with self.uow() as uow:
            # Global lock order (design/02 §7): grant → proposal → accounts →
            # attempt/credential. The proposal id is resolved without a lock.
            proposal_id = (await uow.attempts.get(command.attempt_id)).proposal_id
            reservation = await uow.grants.reservation_for_proposal(proposal_id)
            proposal = await uow.proposals.get_for_update(proposal_id)
            pool = await uow.pools.get_for_update(proposal.pool_id)
            attempt = await uow.attempts.get_for_update(command.attempt_id)
            if attempt.status is AttemptStatus.CONFIRMED:
                return ConfirmSettlementResult(settled=True, replayed=True)
            submission = await uow.rail_operations.by_key(
                proposal.rail,
                RailOperationType.SUBMIT_PAYMENT,
                attempt.idempotency_key,
            )
            if submission is None or not submission.external_ref:
                raise RuntimeError(f"attempt {attempt.id} has no durable settlement reference")
            rail_ref = submission.external_ref
            attempt.confirm(rail_ref)
            entry = pool.commit(proposal.amount, f"commit:{proposal.id}", proposal.id)
            await uow.pools.record_journal(entry)
            if reservation is not None:
                reservation.commit()
            credential = await uow.credentials.for_proposal(proposal.id)
            card_ref = await issuer_card_ref(uow, proposal.rail, proposal.id)
            retire_op: RailOperation | None = None
            if credential is not None and card_ref is not None:
                credential.mark_used()
                retire_op = await self._claim_retire(uow, command, proposal, card_ref, rail_ref)
            proposal.settle()
            now = self.clock.now()
            evidence = self.rails.for_rail(proposal.rail).settlement_evidence(
                rail_ref, command.explorer_url_template
            )
            await uow.ledger_head.append(
                command.mission_id,
                EventDraft(
                    event_type="payment.settled",
                    occurred_at=now,
                    payment_id=proposal.id,
                    payload={
                        "attempt_id": str(attempt.id),
                        "rail_ref": rail_ref,
                        "amount_minor": proposal.amount.amount_minor,
                        "rail": str(proposal.rail),
                        "state": "settled",
                        "provider_id": str(proposal.provider_id),
                        # One rail reference, labelled by the rail that produced it:
                        # a card auth ref is not a tx hash and must never read as one.
                        "card_auth_ref": evidence.card_auth_ref,
                        "tx_hash": evidence.tx_hash,
                        "explorer_url": evidence.explorer_url,
                    },
                ),
            )
            await uow.ledger_head.append(
                command.mission_id,
                EventDraft(
                    event_type="pool.committed",
                    occurred_at=now,
                    payment_id=proposal.id,
                    payload={
                        "pool_key": str(pool.kind),
                        "amount_minor": proposal.amount.amount_minor,
                    },
                ),
            )
            await uow.commit()
        await self.publisher.publish((PaymentSettled(command.mission_id, proposal.id, attempt.id),))
        if retire_op is not None and card_ref is not None:
            await self._retire(command, retire_op, card_ref)
        return ConfirmSettlementResult(settled=True)

    async def recover(self, operation: RailOperation, owner: UUID) -> bool:
        """Recover a worker-owned retirement without replaying the money journal."""
        if operation.status not in {
            RailOperationStatus.IN_PROGRESS,
            RailOperationStatus.PREPARED,
        }:
            return False
        async with self.uow() as uow:
            if not await acquire_operation(uow.rail_operations, operation, owner, self.clock.now()):
                return False
            await uow.commit()
        payload = self._retire_payload(operation)
        if payload["outcome"] != "confirmed":
            return False
        await self._retire(
            ConfirmSettlementCommand(
                MissionId(UUID(payload["mission_id"])),
                AttemptId(UUID(payload["attempt_id"])),
            ),
            operation,
            payload["card_ref"],
        )
        return True

    async def _already_confirmed(self, command: ConfirmSettlementCommand) -> bool:
        async with self.uow() as uow:
            return (await uow.attempts.get(command.attempt_id)).status is AttemptStatus.CONFIRMED

    async def _resume_retirement(self, command: ConfirmSettlementCommand, owner: UUID) -> None:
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
        payload = self._retire_payload(operation)
        await self._retire(command, operation, payload["card_ref"])

    async def _claim_retire(
        self,
        uow: SettlementTransaction,
        command: ConfirmSettlementCommand,
        proposal: PaymentProposal,
        card_ref: str,
        rail_ref: str,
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
                "outcome": "confirmed",
                "mission_id": str(command.mission_id),
                "attempt_id": str(command.attempt_id),
                "card_ref": card_ref,
                "rail_ref": rail_ref,
            },
        )
        await uow.rail_operations.add(operation)
        return operation

    async def _retire(
        self, command: ConfirmSettlementCommand, operation: RailOperation, card_ref: str
    ) -> None:
        if await self.cards.card_state(card_ref) is not CredentialState.RETIRED:
            await self.cards.retire_card(card_ref, operation.idempotency_key)
        async with self.uow() as uow:
            attempt = await uow.attempts.get_for_update(command.attempt_id)
            credential = await uow.credentials.for_proposal(attempt.proposal_id)
            if credential is not None and credential.state is not CredentialState.RETIRED:
                credential.retire()
            await uow.rail_operations.complete(operation.id, card_ref)
            # §5 row 5's "original card retired" needs evidence, not a mutated row.
            await uow.ledger_head.append(
                command.mission_id,
                EventDraft(
                    event_type="credential.retired",
                    occurred_at=self.clock.now(),
                    payment_id=attempt.proposal_id,
                    payload={"state": "retired"},
                ),
            )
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
            "rail_ref": cast(str, payload["rail_ref"]),
        }
