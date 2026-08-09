"""Intent-oriented SQL repository for payment proposals and verdict history."""

from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from procuregraph.application.ports.records import PolicyEvaluation
from procuregraph.domain.payment.proposal import PaymentProposal
from procuregraph.domain.shared.ids import PaymentId
from procuregraph.infrastructure.db import policy_evaluation_converter, proposal_converter
from procuregraph.infrastructure.db.tables import payment_proposals, policy_evaluations


class SqlProposalsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._tracked: dict[PaymentId, PaymentProposal] = {}

    async def add(self, proposal: PaymentProposal) -> None:
        await self._session.execute(
            payment_proposals.insert().values(**proposal_converter.from_domain(proposal))
        )

    async def get(self, proposal_id: PaymentId) -> PaymentProposal | None:
        row = (
            (
                await self._session.execute(
                    select(payment_proposals).where(payment_proposals.c.id == proposal_id)
                )
            )
            .mappings()
            .one_or_none()
        )
        return proposal_converter.to_domain(row) if row is not None else None

    async def get_for_update(self, proposal_id: PaymentId) -> PaymentProposal:
        row = (
            (
                await self._session.execute(
                    select(payment_proposals)
                    .where(payment_proposals.c.id == proposal_id)
                    .with_for_update()
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise KeyError(proposal_id)
        proposal = proposal_converter.to_domain(row)
        self._tracked[proposal_id] = proposal
        return proposal

    async def append_policy_evaluation(self, evaluation: PolicyEvaluation) -> None:
        await self._session.execute(
            policy_evaluations.insert().values(
                **policy_evaluation_converter.from_domain(evaluation)
            )
        )
        await self._session.execute(
            update(payment_proposals)
            .where(payment_proposals.c.id == evaluation.proposal_id)
            .values(current_policy_evaluation_id=evaluation.id)
        )

    async def evaluations_for(self, proposal_id: PaymentId) -> tuple[PolicyEvaluation, ...]:
        rows = (
            (
                await self._session.execute(
                    select(policy_evaluations)
                    .where(policy_evaluations.c.proposal_id == proposal_id)
                    .order_by(policy_evaluations.c.evaluated_at, policy_evaluations.c.id)
                )
            )
            .mappings()
            .all()
        )
        return tuple(policy_evaluation_converter.to_domain(row) for row in rows)

    async def flush(self) -> None:
        for proposal in self._tracked.values():
            values = proposal_converter.from_domain(proposal)
            values.pop("id")
            await self._session.execute(
                update(payment_proposals)
                .where(payment_proposals.c.id == proposal.id)
                .values(**values)
            )


__all__ = ["SqlProposalsRepository"]
