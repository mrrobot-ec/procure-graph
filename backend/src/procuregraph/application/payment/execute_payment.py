"""execute_payment: claim (attempt + rail op, committed) → act (one rail call).

The idempotency key derives from the durable attempt id; the same key replayed
returns the recorded attempt without a second rail call.

Ambiguity is never resolved by guessing: an outcome that may have moved money
(`payment_consumed`) leaves the rail operation `unknown`, keeps the attempt
live, and returns `ambiguous=True` so the caller routes to
`reconcile_rail_status` with the SAME durable operation id and the exact
persisted payload (design/01 correction 8; round-10 item 1).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import cast
from uuid import UUID, uuid4

from procuregraph.application.payment.card_reference import issuer_card_ref
from procuregraph.application.payment.digests import request_digest
from procuregraph.application.payment.operation_leases import acquire_operation, lease_deadline
from procuregraph.application.ports.payment_rails import (
    ExecuteRailRequest,
    PaymentRailCatalog,
    QueryRailRequest,
    RailExecutionResult,
    RailSettlementReport,
)
from procuregraph.application.ports.payment_transactions import (
    ExecutePaymentTransaction,
    ExecutePaymentTransactionFactory,
)
from procuregraph.application.ports.provider_response_artifacts import (
    ProviderResponseArtifact,
)
from procuregraph.application.ports.rail_operations import (
    RailOperation,
    RailOperationStatus,
    RailOperationType,
)
from procuregraph.application.ports.x402_payment import PaymentFailure
from procuregraph.application.ports.x402_status import SettlementStatus
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.payment.attempt import AttemptStatus, PaymentAttempt
from procuregraph.domain.payment.proposal import PaymentProposal
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.errors import DomainError
from procuregraph.domain.shared.id_generator import IdGenerator
from procuregraph.domain.shared.ids import AttemptId, MissionId, PaymentId


class MissingCredentialError(DomainError):
    """Raised when a rain_card payment executes without an issued credential."""


class PaymentExecutionInProgressError(DomainError):
    """The durable submit claim is still leased by another runtime owner."""

    def __init__(self, attempt_id: AttemptId) -> None:
        super().__init__(f"payment attempt {attempt_id} is already in progress")
        self.attempt_id = attempt_id


@dataclass(frozen=True, slots=True)
class _AuthorizedPaymentFacts:
    merchant_id: str
    endpoint_url: str
    amount_minor: int


@dataclass(frozen=True)
class ExecutePaymentCommand:
    mission_id: MissionId
    proposal_id: PaymentId


@dataclass(frozen=True)
class ExecutePaymentResult:
    attempt_id: AttemptId
    submitted: bool
    external_ref: str | None = None
    failure_stage: str | None = None
    replayed: bool = False
    ambiguous: bool = False
    """True when the rail may have taken the money; only reconciliation decides."""
    provider_response: Mapping[str, object] | None = None
    """Untrusted post-purchase data, never an input to payment authorization."""
    provider_response_artifact_id: UUID | None = None
    """Durable bounded parser input; this ID, never the response, is checkpointed."""
    settlement_status: SettlementStatus = SettlementStatus.UNKNOWN
    """Only SETTLED authorizes the graph to enter confirm_settlement."""


@dataclass(frozen=True)
class ExecutePayment:
    """Submit exactly one rail-level payment per proposal (one live attempt)."""

    uow: ExecutePaymentTransactionFactory
    rails: PaymentRailCatalog
    ids: IdGenerator
    clock: Clock
    owner_factory: Callable[[], UUID] = uuid4

    async def execute(self, command: ExecutePaymentCommand) -> ExecutePaymentResult:
        owner = self.owner_factory()
        key = f"attempt:{command.proposal_id}"
        async with self.uow() as uow:
            # The proposal row is the serialization point for attempt creation.  A
            # pre-lock read is only a hint in a multi-worker deployment: another
            # worker can commit the attempt while this worker is waiting.  Always
            # decide after taking the lock so we never try executing -> executing.
            proposal = await uow.proposals.get_for_update(command.proposal_id)
            facts = await self._payment_facts(uow, proposal)
            existing = await uow.attempts.by_idempotency_key(key)
            if existing is not None:
                operation = await uow.rail_operations.by_key(
                    proposal.rail, RailOperationType.SUBMIT_PAYMENT, key
                )
                if operation is None:
                    raise RuntimeError(
                        f"attempt {existing.id} has no durable submit-payment operation"
                    )
                artifact = await uow.provider_response_artifacts.for_attempt(existing.id)
                replay = self._settled_replay(existing, operation, artifact)
                if replay is not None:
                    return replay
                if not await acquire_operation(
                    uow.rail_operations, operation, owner, self.clock.now()
                ):
                    raise PaymentExecutionInProgressError(existing.id)
                await uow.commit()
                attempt = existing
                command = self._persisted_command(operation, command)
            else:
                proposal.begin_execution()
                attempt, operation = await self._claim(uow, proposal, facts, owner)
                await uow.commit()
        outcome = await self._resume(proposal, facts, attempt, existing is not None)
        if isinstance(outcome, PaymentFailure):
            result = await self._settle_failure(attempt, operation, outcome, facts)
            return ExecutePaymentResult(
                attempt_id=result.attempt_id,
                submitted=result.submitted,
                external_ref=result.external_ref,
                failure_stage=result.failure_stage,
                replayed=existing is not None,
                ambiguous=result.ambiguous,
            )
        artifact = await self._complete_submission(command, attempt, operation, outcome)
        return ExecutePaymentResult(
            attempt.id,
            True,
            outcome.external_ref,
            replayed=existing is not None,
            provider_response=outcome.provider_response,
            provider_response_artifact_id=artifact.id if artifact is not None else None,
            settlement_status=outcome.settlement_status,
        )

    async def recover(self, operation: RailOperation, owner: UUID) -> bool:
        """Resume one worker-owned submit claim from its persisted request payload."""
        if operation.status not in {
            RailOperationStatus.IN_PROGRESS,
            RailOperationStatus.PREPARED,
        }:
            return False
        async with self.uow() as uow:
            if not await acquire_operation(uow.rail_operations, operation, owner, self.clock.now()):
                return False
            if operation.attempt_id is None:
                await uow.rail_operations.fail(operation.id, "missing_attempt")
                await uow.commit()
                return True
            attempt = await uow.attempts.get(operation.attempt_id)
            proposal = await uow.proposals.get(operation.proposal_id)
            if proposal is None:
                return False
            facts = await self._payment_facts(uow, proposal)
            await uow.commit()
        command = self._persisted_command(operation)
        outcome = await self._resume(proposal, facts, attempt, True)
        if isinstance(outcome, PaymentFailure):
            await self._settle_failure(attempt, operation, outcome, facts)
        else:
            await self._complete_submission(command, attempt, operation, outcome)
        return True

    @staticmethod
    def _settled_replay(
        attempt: PaymentAttempt,
        operation: RailOperation,
        artifact: ProviderResponseArtifact | None,
    ) -> ExecutePaymentResult | None:
        """Interpret terminal rows; unfinished claims are always resumed or rejected.

        The attempt alone cannot distinguish a completed call from the critical
        crash window after signed bytes were committed but before they were sent.
        A PREPARED operation owns those canonical bytes, so returning ``None``
        deliberately resumes the rail with the same idempotency key.  IN_PROGRESS
        means another worker won the proposal lock and is still preparing; the
        loser returns without racing that preparation.
        """
        if operation.status in {
            RailOperationStatus.PREPARED,
            RailOperationStatus.IN_PROGRESS,
        }:
            return None
        if operation.status is RailOperationStatus.UNKNOWN:
            return ExecutePaymentResult(
                attempt_id=attempt.id,
                submitted=False,
                external_ref=operation.external_ref,
                replayed=True,
                ambiguous=True,
            )
        if operation.status is RailOperationStatus.FAILED:
            return ExecutePaymentResult(
                attempt_id=attempt.id,
                submitted=False,
                failure_stage=operation.failure_class,
                replayed=True,
            )
        return ExecutePaymentResult(
            attempt.id,
            True,
            operation.external_ref or attempt.rail_ref,
            replayed=True,
            provider_response=artifact.payload if artifact is not None else None,
            provider_response_artifact_id=artifact.id if artifact is not None else None,
            settlement_status=(
                SettlementStatus.SETTLED
                if attempt.status is AttemptStatus.CONFIRMED
                else SettlementStatus.UNKNOWN
            ),
        )

    async def _settle_failure(
        self,
        attempt: PaymentAttempt,
        operation: RailOperation,
        outcome: PaymentFailure,
        facts: _AuthorizedPaymentFacts,
    ) -> ExecutePaymentResult:
        """Proven failure is recorded; an ambiguous one is escalated, never assumed."""
        command = ExecutePaymentCommand(attempt.mission_id, attempt.proposal_id)
        ambiguous = outcome.payment_consumed
        async with self.uow() as uow:
            if ambiguous:
                await uow.rail_operations.mark_unknown(operation.id, outcome.reason)
            else:
                await uow.rail_operations.fail(operation.id, outcome.reason)
            await self._record(
                uow,
                command,
                attempt,
                event="payment.settlement_unknown" if ambiguous else "payment.submit_failed",
                ref=None,
            )
            if outcome.stage == "authorize":
                # A scoped-card decline is the product's headline defence; it must be
                # visible as its own ledger row, not buried in a submit failure.
                await uow.ledger_head.append(
                    command.mission_id,
                    EventDraft(
                        event_type="credential.auth_declined",
                        occurred_at=self.clock.now(),
                        payment_id=command.proposal_id,
                        payload={
                            "amount_minor": facts.amount_minor,
                            "declined_reason": outcome.reason,
                            "merchant": facts.merchant_id,
                        },
                    ),
                )
            await uow.commit()
        return ExecutePaymentResult(
            attempt_id=attempt.id,
            submitted=False,
            failure_stage=outcome.stage,
            ambiguous=ambiguous,
        )

    async def _claim(
        self,
        uow: ExecutePaymentTransaction,
        proposal: PaymentProposal,
        facts: _AuthorizedPaymentFacts,
        owner: UUID,
    ) -> tuple[PaymentAttempt, RailOperation]:
        command = ExecutePaymentCommand(proposal.mission_id, proposal.id)
        key = f"attempt:{proposal.id}"
        attempt = PaymentAttempt(
            id=AttemptId(self.ids.new_id()),
            proposal_id=proposal.id,
            mission_id=command.mission_id,
            idempotency_key=key,
        )
        attempt.submit()
        await uow.attempts.add(attempt)
        operation = RailOperation(
            id=self.ids.new_id(),
            rail=proposal.rail,
            operation_type=RailOperationType.SUBMIT_PAYMENT,
            proposal_id=proposal.id,
            attempt_id=attempt.id,
            idempotency_key=key,
            request_digest=request_digest(
                {
                    "amount_minor": proposal.amount.amount_minor,
                    "currency": proposal.amount.currency,
                    "merchant_id": facts.merchant_id,
                    "endpoint_url": facts.endpoint_url,
                }
            ),
            owner=owner,
            lease_expires_at=lease_deadline(self.clock.now()),
            recovery_payload=self._command_payload(command),
        )
        await uow.rail_operations.add(operation)
        return attempt, operation

    async def _resume(
        self,
        proposal: PaymentProposal,
        facts: _AuthorizedPaymentFacts,
        attempt: PaymentAttempt,
        query_first: bool,
    ) -> RailExecutionResult | PaymentFailure:
        if query_first:
            report = await self._query(proposal, attempt)
            if report.status is SettlementStatus.SETTLED:
                # The settlement query proves the money state. Replaying the
                # byte-identical idempotent submission can only recover its
                # cached provider body; it must not change that settled fact.
                response = None
                strategy = self.rails.for_rail(proposal.rail)
                if strategy.provider_response_expected:
                    async with self.uow() as uow:
                        card_ref = await issuer_card_ref(uow, proposal.rail, proposal.id)
                    response = await strategy.recover_provider_response(
                        ExecuteRailRequest(
                            proposal_id=proposal.id,
                            idempotency_key=attempt.idempotency_key,
                            endpoint_url=facts.endpoint_url,
                            merchant_id=facts.merchant_id,
                            amount=proposal.amount,
                            credential_ref=card_ref,
                        ),
                        report.external_ref or "",
                    )
                return RailExecutionResult(
                    report.external_ref or "",
                    provider_response=response,
                    settlement_status=SettlementStatus.SETTLED,
                )
            if report.status is SettlementStatus.FAILED:
                return PaymentFailure("query", "rail_reported_failure", False, False)
            if report.external_ref is not None:
                return PaymentFailure("query", "settlement_unknown", True, True)
        return await self._act(facts, proposal, attempt)

    async def _query(
        self, proposal: PaymentProposal, attempt: PaymentAttempt
    ) -> RailSettlementReport:
        async with self.uow() as uow:
            card_ref = await issuer_card_ref(uow, proposal.rail, proposal.id)
            facts = await self._payment_facts(uow, proposal)
        return await self.rails.for_rail(proposal.rail).query(
            QueryRailRequest(
                attempt.idempotency_key,
                card_ref,
                expected_merchant_id=facts.merchant_id,
                expected_amount_minor=facts.amount_minor,
            )
        )

    async def _complete_submission(
        self,
        command: ExecutePaymentCommand,
        attempt: PaymentAttempt,
        operation: RailOperation,
        outcome: RailExecutionResult,
    ) -> ProviderResponseArtifact | None:
        async with self.uow() as uow:
            artifact = await uow.provider_response_artifacts.for_attempt(attempt.id)
            if artifact is None and outcome.provider_response is not None:
                artifact = ProviderResponseArtifact.from_response(
                    artifact_id=self.ids.new_id(),
                    attempt_id=attempt.id,
                    external_ref=outcome.external_ref,
                    response=outcome.provider_response,
                )
                await uow.provider_response_artifacts.add(artifact)
            await uow.rail_operations.complete(operation.id, outcome.external_ref)
            await self._record(
                uow,
                command,
                attempt,
                event="payment.submitted",
                ref=outcome.external_ref,
            )
            await uow.commit()
        return artifact

    @staticmethod
    def _command_payload(command: ExecutePaymentCommand) -> dict[str, object]:
        return {
            "mission_id": str(command.mission_id),
            "proposal_id": str(command.proposal_id),
        }

    @staticmethod
    def _persisted_command(
        operation: RailOperation, fallback: ExecutePaymentCommand | None = None
    ) -> ExecutePaymentCommand:
        payload = operation.recovery_payload
        if payload is None:
            if fallback is None:
                raise RuntimeError(f"rail operation {operation.id} has no recovery payload")
            return fallback
        return ExecutePaymentCommand(
            mission_id=MissionId(UUID(cast(str, payload["mission_id"]))),
            proposal_id=PaymentId(UUID(cast(str, payload["proposal_id"]))),
        )

    async def _act(
        self,
        facts: _AuthorizedPaymentFacts,
        proposal: PaymentProposal,
        attempt: PaymentAttempt,
    ) -> RailExecutionResult | PaymentFailure:
        async with self.uow() as uow:
            card_ref = await issuer_card_ref(uow, proposal.rail, proposal.id)
        outcome = await self.rails.for_rail(proposal.rail).execute(
            ExecuteRailRequest(
                proposal_id=proposal.id,
                idempotency_key=attempt.idempotency_key,
                endpoint_url=facts.endpoint_url,
                merchant_id=facts.merchant_id,
                amount=proposal.amount,
                credential_ref=card_ref,
            )
        )
        if (
            isinstance(outcome, PaymentFailure)
            and outcome.stage == "prepare"
            and outcome.reason == "missing_credential"
        ):
            raise MissingCredentialError(
                f"proposal {proposal.id} has no issued credential to charge"
            )
        return outcome

    @staticmethod
    async def _payment_facts(
        uow: ExecutePaymentTransaction, proposal: PaymentProposal
    ) -> _AuthorizedPaymentFacts:
        if proposal.offer_id is None:
            raise RuntimeError(f"proposal {proposal.id} has no authorized offer")
        offer = await uow.offers.get(proposal.offer_id)
        if offer.mission_id != proposal.mission_id or offer.provider_id != proposal.provider_id:
            raise RuntimeError(f"proposal {proposal.id} offer binding is invalid")
        return _AuthorizedPaymentFacts(
            offer.merchant_id, offer.endpoint_url, proposal.amount.amount_minor
        )

    async def _record(
        self,
        uow: ExecutePaymentTransaction,
        command: ExecutePaymentCommand,
        attempt: PaymentAttempt,
        *,
        event: str,
        ref: str | None,
    ) -> None:
        await uow.ledger_head.append(
            command.mission_id,
            EventDraft(
                event_type=event,
                occurred_at=self.clock.now(),
                payment_id=command.proposal_id,
                payload={"attempt_id": str(attempt.id), "external_ref": ref},
            ),
        )
