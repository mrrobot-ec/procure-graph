"""reconcile_rail_status: the four-way branch (design/01 correction 8).

settled → confirm_settlement runs FIRST; proven-failed → compensate; unknown →
hold the reservation + settlement_unknown + open a case (NEVER auto-compensate);
amount OR merchant mismatch → security incident with authority frozen and
nothing released.

Locks follow the round-10 global order (grant → proposal → attempt/credential);
`proposal_id` is resolved with a non-locking read so the proposal lock is taken
before the attempt lock.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import cast
from uuid import UUID, uuid4

from procuregraph.application.payment.card_reference import issuer_card_ref
from procuregraph.application.payment.compensate import Compensate, CompensateCommand
from procuregraph.application.payment.confirm_settlement import (
    ConfirmSettlement,
    ConfirmSettlementCommand,
)
from procuregraph.application.payment.operation_leases import acquire_operation, lease_deadline
from procuregraph.application.ports.card_lifecycle import CardLifecyclePort
from procuregraph.application.ports.event_publisher import EventPublisher
from procuregraph.application.ports.payment_rails import PaymentRailCatalog, QueryRailRequest
from procuregraph.application.ports.payment_transactions import (
    ReconcileRailTransaction,
    ReconcileRailTransactionFactory,
)
from procuregraph.application.ports.rail_operations import (
    RailOperation,
    RailOperationStatus,
    RailOperationType,
)
from procuregraph.application.ports.reconciliation_cases import ReconciliationCase
from procuregraph.application.ports.x402_status import SettlementStatus
from procuregraph.domain.agents.events import SpendGrantRevoked
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.payment.attempt import AttemptStatus, PaymentAttempt
from procuregraph.domain.payment.credential import Credential, CredentialState
from procuregraph.domain.payment.events import SettlementUnknown
from procuregraph.domain.payment.proposal import PaymentProposal
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.id_generator import IdGenerator
from procuregraph.domain.shared.ids import AgentId, AttemptId, MissionId, PaymentId

SETTLEMENT_UNKNOWN = "settlement_unknown"
SETTLEMENT_UNKNOWN_EVENT = "payment.settlement_unknown"
SETTLEMENT_MISMATCH = "settlement_mismatch"
SCOPE_PROBE_APPROVED = "scope_probe_approved"


class ReconcileBranch(StrEnum):
    CONFIRMED = "confirmed"
    COMPENSATED = "compensated"
    HELD_UNKNOWN = "held_unknown"
    SECURITY_INCIDENT = "security_incident"


@dataclass(frozen=True)
class ReconcileRailStatusCommand:
    mission_id: MissionId
    attempt_id: AttemptId
    agent_id: AgentId


@dataclass(frozen=True)
class ReconcileRailStatusResult:
    branch: ReconcileBranch
    external_ref: str | None = None
    mismatch_reason: str | None = None


@dataclass(frozen=True)
class _RailReport:
    status: SettlementStatus
    external_ref: str | None
    amount_minor: int | None
    merchant_id: str | None = None


@dataclass(frozen=True)
class ReconcileRailStatus:
    """Query the rail, then take exactly one of the four typed branches."""

    uow: ReconcileRailTransactionFactory
    rails: PaymentRailCatalog
    confirm: ConfirmSettlement
    compensate: Compensate
    ids: IdGenerator
    clock: Clock
    publisher: EventPublisher
    # Optional only so the graph composition root can adopt it in a follow-up;
    # when absent the freeze is claimed durably but the issuer call is skipped.
    cards: CardLifecyclePort | None = None
    owner_factory: Callable[[], UUID] = uuid4

    async def execute(self, command: ReconcileRailStatusCommand) -> ReconcileRailStatusResult:
        owner = self.owner_factory()
        async with self.uow() as uow:
            proposal_id = (await uow.attempts.get(command.attempt_id)).proposal_id
            proposal = await uow.proposals.get_for_update(proposal_id)
            attempt = await uow.attempts.get_for_update(command.attempt_id)
            submission = await uow.rail_operations.by_key(
                proposal.rail,
                RailOperationType.SUBMIT_PAYMENT,
                attempt.idempotency_key,
            )
        report = await self._query(attempt, proposal)
        if submission is not None and submission.failure_class == SCOPE_PROBE_APPROVED:
            return await self._security_incident(
                command,
                proposal,
                report,
                SCOPE_PROBE_APPROVED,
                owner,
            )
        if report.status is SettlementStatus.SETTLED:
            mismatch = await self._mismatch_reason(proposal, report)
            if mismatch is not None:
                return await self._security_incident(command, proposal, report, mismatch, owner)
            if submission is None or report.external_ref is None:
                return await self._hold_unknown(command, attempt, proposal.rail, owner)
            # The typed issuer query is the durable proof that an ambiguous
            # submission settled.  Record its reference before the money
            # transaction so a crash between these commits can resume by ID.
            async with self.uow() as uow:
                await uow.rail_operations.complete(submission.id, report.external_ref)
                await uow.commit()
            await self.confirm.execute(
                ConfirmSettlementCommand(
                    mission_id=command.mission_id,
                    attempt_id=command.attempt_id,
                )
            )
            return ReconcileRailStatusResult(
                branch=ReconcileBranch.CONFIRMED, external_ref=report.external_ref
            )
        if report.status is SettlementStatus.FAILED:
            await self.compensate.execute(
                CompensateCommand(
                    mission_id=command.mission_id,
                    attempt_id=command.attempt_id,
                    reason="rail_reported_failure",
                )
            )
            return ReconcileRailStatusResult(branch=ReconcileBranch.COMPENSATED)
        return await self._hold_unknown(command, attempt, proposal.rail, owner)

    async def recover(self, operation: RailOperation, owner: UUID) -> bool:
        """Complete one worker-owned freeze intent by querying issuer state first."""
        if operation.status not in {
            RailOperationStatus.IN_PROGRESS,
            RailOperationStatus.PREPARED,
        }:
            return False
        async with self.uow() as uow:
            if not await acquire_operation(uow.rail_operations, operation, owner, self.clock.now()):
                return False
            await uow.commit()
        await self._freeze((operation, self._freeze_card_ref(operation)))
        return True

    async def _mismatch_reason(self, proposal: PaymentProposal, report: _RailReport) -> str | None:
        """A settled report must match the authorized amount AND merchant."""
        if report.amount_minor != proposal.amount.amount_minor:
            return "amount_mismatch"
        if report.merchant_id is None:
            return None
        async with self.uow() as uow:
            credential = await uow.credentials.for_proposal(proposal.id)
        if credential is None:
            return None
        if report.merchant_id != credential.scope.merchant_lock:
            return "merchant_mismatch"
        return None

    async def _query(self, attempt: PaymentAttempt, proposal: PaymentProposal) -> _RailReport:
        async with self.uow() as uow:
            card_ref = await issuer_card_ref(uow, proposal.rail, proposal.id)
        report = await self.rails.for_rail(proposal.rail).query(
            QueryRailRequest(
                attempt.idempotency_key,
                card_ref,
                expected_merchant_id=await self._expected_merchant(proposal),
                expected_amount_minor=proposal.amount.amount_minor,
            )
        )
        return _RailReport(
            status=report.status,
            external_ref=report.external_ref,
            amount_minor=report.amount_minor,
            merchant_id=report.merchant_id,
        )

    async def _expected_merchant(self, proposal: PaymentProposal) -> str | None:
        if proposal.offer_id is None:
            return None
        async with self.uow() as uow:
            return (await uow.offers.get(proposal.offer_id)).merchant_id

    async def _hold_unknown(
        self,
        command: ReconcileRailStatusCommand,
        attempt: PaymentAttempt,
        rail: Rail,
        owner: UUID,
    ) -> ReconcileRailStatusResult:
        freeze: tuple[RailOperation, str] | None = None
        async with self.uow() as uow:
            held = await uow.attempts.get_for_update(command.attempt_id)
            self._hold(held)
            await self._open_case(uow, command.attempt_id, SETTLEMENT_UNKNOWN)
            freeze = await self._claim_freeze(uow, command, rail, held.proposal_id, owner)
            await uow.ledger_head.append(
                command.mission_id,
                EventDraft(
                    event_type=SETTLEMENT_UNKNOWN_EVENT,
                    occurred_at=self.clock.now(),
                    payment_id=held.proposal_id,
                    payload={"attempt_id": str(command.attempt_id)},
                ),
            )
            await uow.commit()
        await self._freeze(freeze)
        await self.publisher.publish(
            (SettlementUnknown(command.mission_id, attempt.proposal_id, attempt.id),)
        )
        return ReconcileRailStatusResult(branch=ReconcileBranch.HELD_UNKNOWN)

    async def _security_incident(
        self,
        command: ReconcileRailStatusCommand,
        proposal: PaymentProposal,
        report: _RailReport,
        mismatch_reason: str,
        owner: UUID,
    ) -> ReconcileRailStatusResult:
        freeze: tuple[RailOperation, str] | None = None
        async with self.uow() as uow:
            proposal_id = (await uow.attempts.get(command.attempt_id)).proposal_id
            grant = await uow.grants.mission_grant_for_update(command.agent_id, command.mission_id)
            revoked = False
            if grant is not None and grant.is_active:
                grant.revoke(self.clock.now())
                revoked = True
            held = await uow.attempts.get_for_update(command.attempt_id)
            self._hold(held)
            case_reason = (
                SCOPE_PROBE_APPROVED
                if mismatch_reason == SCOPE_PROBE_APPROVED
                else SETTLEMENT_MISMATCH
            )
            await self._open_case(uow, command.attempt_id, case_reason)
            freeze = await self._claim_freeze(uow, command, proposal.rail, proposal_id, owner)
            await uow.ledger_head.append(
                command.mission_id,
                EventDraft(
                    event_type="security.incident",
                    occurred_at=self.clock.now(),
                    payment_id=held.proposal_id,
                    payload={
                        "kind": case_reason,
                        "reason": mismatch_reason,
                        "attempt_id": str(command.attempt_id),
                        "reported_amount_minor": report.amount_minor,
                        "reported_merchant_id": report.merchant_id,
                        "reported_ref": report.external_ref,
                        "grant_revoked": revoked,
                    },
                ),
            )
            await uow.commit()
        await self._freeze(freeze)
        if revoked and grant is not None:
            await self.publisher.publish((SpendGrantRevoked(command.agent_id, grant.id),))
        return ReconcileRailStatusResult(
            branch=ReconcileBranch.SECURITY_INCIDENT, mismatch_reason=mismatch_reason
        )

    @staticmethod
    def _hold(attempt: PaymentAttempt) -> None:
        """Move a live attempt to settlement_unknown; never release the reservation."""
        if attempt.status is AttemptStatus.PENDING:
            attempt.submit()
        if attempt.status is AttemptStatus.SUBMITTED:
            attempt.begin_reconciliation()
        if attempt.status is AttemptStatus.RECONCILING:
            attempt.hold_as_settlement_unknown()

    async def _open_case(
        self, uow: ReconcileRailTransaction, attempt_id: AttemptId, reason: str
    ) -> None:
        if await uow.reconciliation_cases.for_attempt(attempt_id) is None:
            await uow.reconciliation_cases.open(
                ReconciliationCase(id=self.ids.new_id(), attempt_id=attempt_id, reason=reason)
            )

    async def _claim_freeze(
        self,
        uow: ReconcileRailTransaction,
        command: ReconcileRailStatusCommand,
        rail: Rail,
        proposal_id: PaymentId,
        owner: UUID,
    ) -> tuple[RailOperation, str] | None:
        """Lock the credential and claim the freeze rail op inside this transaction."""
        credential = await uow.credentials.for_proposal(proposal_id)
        card_ref = await issuer_card_ref(uow, rail, proposal_id)
        if credential is None or card_ref is None:
            return None
        self._lock(credential)
        key = f"freeze:{proposal_id}"
        existing = await uow.rail_operations.by_key(rail, RailOperationType.FREEZE_CARD, key)
        if existing is not None:
            if await acquire_operation(uow.rail_operations, existing, owner, self.clock.now()):
                return existing, self._freeze_card_ref(existing)
            return None
        operation = RailOperation(
            id=self.ids.new_id(),
            rail=rail,
            operation_type=RailOperationType.FREEZE_CARD,
            proposal_id=proposal_id,
            credential_id=credential.id,
            idempotency_key=key,
            request_digest=card_ref,
            owner=owner,
            lease_expires_at=lease_deadline(self.clock.now()),
            recovery_payload={
                "mission_id": str(command.mission_id),
                "attempt_id": str(command.attempt_id),
                "agent_id": str(command.agent_id),
                "card_ref": card_ref,
            },
        )
        await uow.rail_operations.add(operation)
        return operation, card_ref

    @staticmethod
    def _lock(credential: Credential) -> None:
        if credential.state is CredentialState.ACTIVE:
            credential.lock()

    async def _freeze(self, claim: tuple[RailOperation, str] | None) -> None:
        """Act after the claim committed; absent a lifecycle port the claim stands."""
        if claim is None or self.cards is None:
            return
        operation, card_ref = claim
        if await self.cards.card_state(card_ref) is CredentialState.ACTIVE:
            await self.cards.freeze_card(card_ref, operation.idempotency_key)
        async with self.uow() as uow:
            await uow.rail_operations.complete(operation.id, card_ref)
            await uow.commit()

    @staticmethod
    def _freeze_card_ref(operation: RailOperation) -> str:
        payload = operation.recovery_payload
        if payload is None:
            return operation.request_digest
        return cast(str, payload["card_ref"])
