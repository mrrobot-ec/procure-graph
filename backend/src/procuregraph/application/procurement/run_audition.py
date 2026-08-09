"""run_audition: one blind audition (paid production or free trial) → typed result.

THE BUYER GRADES. Every provider is sent the same hidden tickets without their
expected labels and returns predicted labels; this use case measures the call
client-side, grades the labels against its own answer key under the
deterministic rubric (`domain/scoring/rubric.py`), and records the result as
evidence. No quality figure anywhere in the system originates from a provider.

Expected provider failures return AuditionFailure data, never exceptions.
Benchmark-pool money integration runs through the normal proposal gate at the
graph layer (audition proposals); this use case executes and records evidence.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import NAMESPACE_URL, UUID, uuid5

from procuregraph.application.ports.audition_runner import (
    AuditionLabels,
    AuditionMeasurement,
    AuditionRun,
    AuditionRunnerPort,
    InvocationFailure,
    labels_from_results,
)
from procuregraph.application.ports.auditions import AuditionEvidence
from procuregraph.application.ports.hidden_sets import HiddenSetPort
from procuregraph.application.ports.offers import ProviderOffer
from procuregraph.application.ports.tasks import ProcurementTask, TaskKind, TaskStatus
from procuregraph.application.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from procuregraph.application.ports.x402_payment import (
    PaymentFailure,
    PaymentRequest,
    Receipt,
    X402PaymentPort,
)
from procuregraph.domain.budget.pool import PoolKind
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.payment.proposal import PaymentProposal
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.payment.states import ProposalState
from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.scoring.rubric import grade_labels
from procuregraph.domain.shared.clock import Clock, elapsed_ms
from procuregraph.domain.shared.id_generator import IdGenerator
from procuregraph.domain.shared.ids import MissionId, OfferId, PaymentId, ProviderId, TaskId
from procuregraph.domain.shared.money import USD, Money
from procuregraph.domain.shared.quality import BasisPoints


@dataclass(frozen=True)
class RunAuditionCommand:
    mission_id: MissionId
    offer_id: OfferId
    dataset_ref: str


@dataclass(frozen=True)
class AuditionSuccess:
    evidence_id: UUID
    provider_id: ProviderId
    quality: BasisPoints
    cost: Money


@dataclass(frozen=True)
class AuditionFailure:
    provider_id: ProviderId
    stage: str
    retryable: bool
    payment_consumed: bool


AuditionResult = AuditionSuccess | AuditionFailure


def _graded(
    labels: AuditionLabels, answer_key: Mapping[str, str], tx_hash: str | None = None
) -> AuditionMeasurement:
    """Apply the buyer's rubric; the provider supplied labels, never a score."""
    graded = grade_labels(answer_key, labels.labels)
    samples = (
        *labels.raw_samples,
        f"graded {graded.correct}/{graded.total} correct",
    )
    return AuditionMeasurement(
        quality_bp=graded.quality.value,
        latency_ms=labels.latency_ms,
        raw_samples=samples,
        tx_hash=tx_hash,
    )


@dataclass(frozen=True)
class RunAudition:
    """Every provider processes the SAME hidden set; results become evidence rows."""

    uow: UnitOfWorkFactory
    x402: X402PaymentPort
    runner: AuditionRunnerPort
    hidden_sets: HiddenSetPort
    ids: IdGenerator
    clock: Clock

    async def execute(self, command: RunAuditionCommand) -> AuditionResult:
        async with self.uow() as uow:
            offer = await uow.offers.get(command.offer_id)
            evidence_class = _evidence_class(offer)
            task = await self._audition_task(uow, offer)
            await uow.commit()
        outcome = await self._invoke(command, offer, task.id, evidence_class)
        async with self.uow() as uow:
            result = await self._record(uow, offer, task, evidence_class, outcome)
            await uow.commit()
        return result

    async def _audition_task(self, uow: UnitOfWork, offer: ProviderOffer) -> ProcurementTask:
        existing = await uow.tasks.audition_task_for(offer.mission_id, offer.provider_id)
        if existing is not None:
            return existing
        task = ProcurementTask(
            id=TaskId(self.ids.new_id()),
            mission_id=offer.mission_id,
            kind=TaskKind.AUDITION,
            provider_id=offer.provider_id,
            status=TaskStatus.RUNNING,
        )
        await uow.tasks.add(task)
        await uow.ledger_head.append(
            offer.mission_id,
            EventDraft(
                event_type="audition.started",
                occurred_at=self.clock.now(),
                task_id=task.id,
                payload={"provider_id": str(offer.provider_id)},
            ),
        )
        return task

    async def _invoke(
        self,
        command: RunAuditionCommand,
        offer: ProviderOffer,
        task_id: TaskId,
        evidence_class: EvidenceClass,
    ) -> tuple[AuditionMeasurement, Money] | AuditionFailure:
        """Paid auditions claim-then-act on the durable audition id.

        The claim for a micro-payment is the prepared-payload row the x402
        engine writes under this key BEFORE it sends (design/02 §7): a crash
        after the call leaves signed bytes that the retry re-sends verbatim, so
        the money is traceable and never double-signed. A `rail_operations` row
        cannot carry this claim today — `rail_operations.proposal_id` is NOT
        NULL (design/02 §3) and audition micro-payments have no proposal; see
        the handoff note in the wave-2 fix report.
        """
        key = f"audition:{task_id}"
        tickets = self.hidden_sets.tickets(command.dataset_ref)
        answer_key = self.hidden_sets.answer_key(command.dataset_ref)
        if evidence_class is EvidenceClass.MEASURED_PRODUCTION:
            started = self.clock.now()
            outcome = await self.x402.pay(
                PaymentRequest(
                    endpoint_url=offer.endpoint_url,
                    max_amount=offer.audition_price,
                    body={
                        "dataset_ref": command.dataset_ref,
                        "items": [{"id": t.id, "text": t.text} for t in tickets],
                    },
                ),
                idempotency_key=key,
            )
            if isinstance(outcome, PaymentFailure):
                # payment_consumed is carried through untouched: an ambiguous
                # audition is never recorded as a proven non-payment.
                return AuditionFailure(
                    provider_id=offer.provider_id,
                    stage=outcome.stage,
                    retryable=outcome.retryable,
                    payment_consumed=outcome.payment_consumed,
                )
            return self._grade_paid(offer, outcome, answer_key, elapsed_ms(self.clock, started))
        endpoint = offer.trial_endpoint_url or offer.endpoint_url
        run = await self.runner.run(
            AuditionRun(
                endpoint_url=endpoint,
                dataset_ref=command.dataset_ref,
                idempotency_key=key,
                tickets=tickets,
            )
        )
        if isinstance(run, InvocationFailure):
            return AuditionFailure(
                provider_id=offer.provider_id,
                stage=run.stage,
                retryable=run.retryable,
                payment_consumed=False,
            )
        return (_graded(run, answer_key), Money.zero(USD))

    def _grade_paid(
        self,
        offer: ProviderOffer,
        receipt: Receipt,
        answer_key: Mapping[str, str],
        latency_ms: int,
    ) -> tuple[AuditionMeasurement, Money] | AuditionFailure:
        """Grade the paid endpoint's reply; the money is already spent either way."""
        labels = labels_from_results(receipt.payload, latency_ms)
        if isinstance(labels, InvocationFailure):
            return AuditionFailure(
                provider_id=offer.provider_id,
                stage=labels.stage,
                retryable=labels.retryable,
                payment_consumed=True,
            )
        return (_graded(labels, answer_key, tx_hash=receipt.tx_hash), receipt.amount)

    async def _record(
        self,
        uow: UnitOfWork,
        offer: ProviderOffer,
        task: ProcurementTask,
        evidence_class: EvidenceClass,
        outcome: tuple[AuditionMeasurement, Money] | AuditionFailure,
    ) -> AuditionResult:
        if evidence_class is EvidenceClass.MEASURED_PRODUCTION:
            await self._record_paid_budget(uow, offer, task, outcome)
        if isinstance(outcome, AuditionFailure):
            await uow.tasks.update_status(task.id, TaskStatus.FAILED)
            await uow.ledger_head.append(
                offer.mission_id,
                EventDraft(
                    event_type="audition.failed",
                    occurred_at=self.clock.now(),
                    task_id=task.id,
                    payload={
                        "provider_id": str(offer.provider_id),
                        "stage": outcome.stage,
                        "retryable": outcome.retryable,
                        "payment_consumed": outcome.payment_consumed,
                    },
                ),
            )
            return outcome
        measurement, cost = outcome
        evidence = AuditionEvidence(
            id=self.ids.new_id(),
            mission_id=offer.mission_id,
            task_id=task.id,
            provider_id=offer.provider_id,
            offer_id=offer.id,
            evidence_class=evidence_class,
            quality=BasisPoints(measurement.quality_bp),
            latency_ms=measurement.latency_ms,
            cost=cost,
            raw_samples=measurement.raw_samples,
        )
        await uow.auditions.add(evidence)
        await uow.tasks.update_status(task.id, TaskStatus.DONE)
        await uow.ledger_head.append(
            offer.mission_id,
            EventDraft(
                event_type="audition.completed",
                occurred_at=self.clock.now(),
                task_id=task.id,
                payload={
                    "provider_id": str(offer.provider_id),
                    "evidence_class": evidence_class.value,
                    "quality_bp": measurement.quality_bp,
                    "latency_ms": measurement.latency_ms,
                    "cost_minor": cost.amount_minor,
                    "raw_samples": list(measurement.raw_samples),
                    # §5 row 2 needs chain evidence on the row that paid for it:
                    # auditions are the x402 spend, purchases are the card spend.
                    "rail": "x402" if measurement.tx_hash else "trial",
                    "tx_hash": measurement.tx_hash,
                },
            ),
        )
        return AuditionSuccess(
            evidence_id=evidence.id,
            provider_id=offer.provider_id,
            quality=evidence.quality,
            cost=cost,
        )

    async def _record_paid_budget(
        self,
        uow: UnitOfWork,
        offer: ProviderOffer,
        task: ProcurementTask,
        outcome: tuple[AuditionMeasurement, Money] | AuditionFailure,
    ) -> None:
        """Journal a provider-confirmed x402 micro-payment exactly once."""
        if isinstance(outcome, AuditionFailure):
            return
        proposal_id = _paid_proposal_id(task.id)
        existing = await uow.proposals.get(proposal_id)
        if existing is not None and existing.state is ProposalState.SETTLED:
            return
        _, cost = outcome
        pools = await uow.pools.with_accounts_locked(offer.mission_id)
        pool = next(pool for pool in pools if pool.kind is PoolKind.BENCHMARK)
        proposal = PaymentProposal(
            id=proposal_id,
            mission_id=offer.mission_id,
            pool_id=pool.id,
            task_id=task.id,
            provider_id=offer.provider_id,
            rail=Rail.X402,
            amount=offer.audition_price,
            offer_id=offer.id,
        )
        proposal.allow()
        proposal.reserve()
        proposal.begin_execution()
        await uow.proposals.add(proposal)
        await uow.pools.record_journal(
            pool.reserve(proposal.amount, f"reserve:{proposal.id}", proposal.id)
        )
        await uow.pools.record_journal(pool.commit(cost, f"commit:{proposal.id}", proposal.id))
        remainder = proposal.amount - cost
        if remainder.is_positive:
            await uow.pools.record_journal(
                pool.release(remainder, f"release:{proposal.id}", proposal.id)
            )
        proposal.settle()


def _evidence_class(offer: ProviderOffer) -> EvidenceClass:
    """Derive trust tier from persisted facts; checkpoint data cannot choose it."""
    if offer.rail is Rail.X402:
        return EvidenceClass.MEASURED_PRODUCTION
    if offer.rail is Rail.RAIN_CARD and offer.trial_endpoint_url:
        return EvidenceClass.MEASURED_TRIAL
    raise RuntimeError(f"offer {offer.id} has no auditable endpoint")


def _paid_proposal_id(task_id: TaskId) -> PaymentId:
    return PaymentId(uuid5(NAMESPACE_URL, f"procuregraph-audition-payment:{task_id}"))
