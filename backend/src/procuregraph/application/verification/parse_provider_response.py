"""Classify post-purchase provider data against trusted persisted purchase facts."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from procuregraph.application.ports.provider_response_parser import (
    ProviderResponseContext,
    ProviderResponseParserPort,
)
from procuregraph.application.ports.unit_of_work import UnitOfWorkFactory
from procuregraph.domain.mandate.mandate import Mandate
from procuregraph.domain.payment.proposal import PaymentProposal
from procuregraph.domain.shared.errors import DomainError
from procuregraph.domain.shared.ids import MissionId, PaymentId


class ProviderResponseContextError(DomainError):
    """Raised when persisted facts cannot describe the completed purchase."""


@dataclass(frozen=True)
class ParseProviderResponseCommand:
    mission_id: MissionId
    proposal_id: PaymentId
    provider_response_artifact_id: UUID


@dataclass(frozen=True)
class ParseProviderResponseResult:
    flags: tuple[str, ...]


@dataclass(frozen=True)
class ParseProviderResponse:
    """Let the buyer propose flags only; never use provider data as spend input."""

    uow: UnitOfWorkFactory
    parser: ProviderResponseParserPort

    async def execute(self, command: ParseProviderResponseCommand) -> ParseProviderResponseResult:
        async with self.uow() as uow:
            mandate = await uow.mandates.get(command.mission_id)
            proposal = await uow.proposals.get(command.proposal_id)
            if mandate is None or proposal is None or proposal.offer_id is None:
                raise ProviderResponseContextError(
                    "provider response requires a persisted mandate and selected-offer proposal"
                )
            offer = await uow.offers.get(proposal.offer_id)
            artifact = await uow.provider_response_artifacts.get(
                command.provider_response_artifact_id
            )
            if artifact is None:
                raise ProviderResponseContextError("provider response artifact does not exist")
            attempt = await uow.attempts.get(artifact.attempt_id)
            if attempt.proposal_id != proposal.id or attempt.mission_id != mandate.id:
                raise ProviderResponseContextError(
                    "provider response artifact belongs to another purchase"
                )
        flags = await self.parser.parse(
            ProviderResponseContext(
                mandate=_mandate_context(mandate),
                scorer_decision=_scorer_context(proposal, offer.merchant_id),
                idempotency_key=f"attempt:{proposal.id}",
                policy_defaults={"expires_after_minutes": mandate.expires_after_minutes},
                provider_response=artifact.payload,
            )
        )
        return ParseProviderResponseResult(flags)


def _mandate_context(mandate: Mandate) -> Mapping[str, object]:
    return {
        "objective": mandate.objective,
        "quantity": mandate.quantity,
        "minimum_quality_bp": mandate.minimum_quality.value,
        "deadline_seconds": mandate.deadline_seconds,
        "total_budget_minor": mandate.budget.amount_minor,
        "allowed_categories": list(mandate.allowed_categories),
        "recurring_purchase_allowed": mandate.recurring_purchase_allowed,
    }


def _scorer_context(proposal: PaymentProposal, merchant_id: str) -> Mapping[str, object]:
    return {
        "merchant_id": merchant_id,
        "provider_id": str(proposal.provider_id),
        "offer_id": str(proposal.offer_id),
        "rail": str(proposal.rail),
        "amount_minor": proposal.amount.amount_minor,
        "currency": proposal.amount.currency,
        "pool_id": str(proposal.pool_id),
        "mandate_task_ref": str(proposal.task_id),
    }
