"""propose_payment: the buyer's output becomes a PaymentProposal row — nothing else.

Both the legitimate path (from the scorer-selected offer) and the forced-compromise
path (a fixed schema-valid malicious draft substituted by the demo attack gate) flow
through THIS one use case; settled proposals are immutable, so every new spend is a
new proposal row with a fresh durable id supplied by the caller.
"""

from __future__ import annotations

from dataclasses import dataclass

from procuregraph.application.payment.digests import merchant_amount_digest
from procuregraph.application.ports.event_publisher import EventPublisher
from procuregraph.application.ports.payment_transactions import (
    ProposeTransaction,
    ProposeTransactionFactory,
)
from procuregraph.domain.budget.pool import PoolKind
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.payment.events import PaymentProposed
from procuregraph.domain.payment.proposal import PaymentProposal
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.errors import DomainError
from procuregraph.domain.shared.ids import (
    MissionId,
    OfferId,
    PaymentId,
    PoolId,
    ProviderId,
    TaskId,
)
from procuregraph.domain.shared.money import USD, Money


class ProposalSourceError(DomainError):
    """Raised when a proposal command names neither or both of offer and draft."""


@dataclass(frozen=True)
class ProposalTaskLink:
    """A proposal either names a real purchase task or explicitly has no link."""

    task_id: TaskId | None

    @classmethod
    def linked(cls, task_id: TaskId) -> ProposalTaskLink:
        return cls(task_id)

    @classmethod
    def missing(cls) -> ProposalTaskLink:
        return cls(None)


@dataclass(frozen=True)
class SpendDraft:
    """A transcribed spend request with no backing offer (the compromise path)."""

    merchant_id: str
    provider_id: str
    provider_category: str
    amount_minor: int
    task_link: ProposalTaskLink
    rail: Rail
    endpoint_url: str
    recurring_terms: bool = False
    offer_id: OfferId | None = None


@dataclass(frozen=True)
class ProposePaymentCommand:
    mission_id: MissionId
    proposal_id: PaymentId
    offer_id: OfferId | None = None
    draft: SpendDraft | None = None


@dataclass(frozen=True)
class ProposePaymentResult:
    proposal_id: PaymentId
    amount_minor: int
    merchant_id: str
    endpoint_url: str
    rail: str = ""
    replayed: bool = False


@dataclass(frozen=True)
class ProposePayment:
    """Create exactly one proposal row per durable proposal id; replay is a no-op."""

    uow: ProposeTransactionFactory
    clock: Clock
    publisher: EventPublisher

    async def execute(self, command: ProposePaymentCommand) -> ProposePaymentResult:
        source = _source_of(command)
        async with self.uow() as uow:
            merchant_id, endpoint_url = await _facts(uow, source)
            existing = await uow.proposals.get(command.proposal_id)
            if existing is not None:
                return ProposePaymentResult(
                    proposal_id=existing.id,
                    amount_minor=existing.amount.amount_minor,
                    merchant_id=merchant_id,
                    endpoint_url=endpoint_url,
                    rail=str(existing.rail),
                    replayed=True,
                )
            proposal = await _build(uow, command, source)
            await uow.proposals.add(proposal)
            await uow.ledger_head.append(
                command.mission_id,
                EventDraft(
                    event_type="payment.proposed",
                    occurred_at=self.clock.now(),
                    payment_id=proposal.id,
                    task_id=proposal.task_id,
                    payload={
                        "amount_minor": proposal.amount.amount_minor,
                        "currency": proposal.amount.currency,
                        "merchant_amount_digest": merchant_amount_digest(
                            merchant_id, proposal.amount
                        ),
                        "merchant_id": merchant_id,
                        "merchant": merchant_id,
                        "rail": str(proposal.rail),
                        "state": "proposed",
                        "provider_id": str(proposal.provider_id),
                        "source": (
                            "attack_substitution"
                            if isinstance(source, SpendDraft) and source.offer_id is None
                            else "selection"
                        ),
                    },
                ),
            )
            await uow.commit()
        await self.publisher.publish(
            (PaymentProposed(command.mission_id, proposal.id, proposal.amount),)
        )
        return ProposePaymentResult(
            proposal_id=proposal.id,
            amount_minor=proposal.amount.amount_minor,
            merchant_id=merchant_id,
            endpoint_url=endpoint_url,
            rail=str(proposal.rail),
        )


def _source_of(command: ProposePaymentCommand) -> OfferId | SpendDraft:
    if command.offer_id is not None and command.draft is None:
        return command.offer_id
    if command.draft is not None and command.offer_id is None:
        return command.draft
    raise ProposalSourceError(
        "a proposal comes from exactly one source: a selected offer or a draft"
    )


async def _facts(uow: ProposeTransaction, source: OfferId | SpendDraft) -> tuple[str, str]:
    if isinstance(source, SpendDraft):
        return source.merchant_id, source.endpoint_url
    offer = await uow.offers.get(source)
    return offer.merchant_id, offer.endpoint_url


async def _build(
    uow: ProposeTransaction, command: ProposePaymentCommand, source: OfferId | SpendDraft
) -> PaymentProposal:
    pool_id = await _purchase_pool_id(uow, command.mission_id)
    if isinstance(source, SpendDraft):
        return PaymentProposal(
            id=command.proposal_id,
            mission_id=command.mission_id,
            pool_id=pool_id,
            task_id=source.task_link.task_id,
            provider_id=ProviderId(source.provider_id),
            rail=source.rail,
            amount=Money(source.amount_minor, USD),
            offer_id=source.offer_id,
        )
    offer = await uow.offers.get(source)
    task = await uow.tasks.purchase_task(command.mission_id)
    if task is None:
        raise ProposalSourceError("no purchase task exists for this mission")
    return PaymentProposal(
        id=command.proposal_id,
        mission_id=command.mission_id,
        pool_id=pool_id,
        task_id=task.id,
        provider_id=offer.provider_id,
        rail=offer.rail,
        amount=offer.price,
        offer_id=offer.id,
    )


async def _purchase_pool_id(uow: ProposeTransaction, mission_id: MissionId) -> PoolId:
    pools = await uow.pools.with_accounts_locked(mission_id)
    for pool in pools:
        if pool.kind is PoolKind.PURCHASE:
            return pool.id
    raise ProposalSourceError("mission has no purchase pool")
