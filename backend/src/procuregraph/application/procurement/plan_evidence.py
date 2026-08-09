"""plan_evidence: the deterministic beat-2 decision, from repo facts to EvidencePlan."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum

from procuregraph.application.ports.provider_evidence_queries import (
    ProviderEvidenceProfile,
    ProviderEvidenceQueriesPort,
    ReusableEvidenceQuery,
    ReusableEvidenceSet,
)
from procuregraph.application.ports.unit_of_work import UnitOfWorkFactory
from procuregraph.application.procurement.evidence_reuse_policy import EvidenceReusePolicy
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.evidence.hashing import JsonValue
from procuregraph.domain.mandate.evidence_plan import (
    DeadlineImpact,
    EvidenceDecisionInput,
    EvidenceFreshness,
    EvidencePlan,
    decide_evidence_plan,
)
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.ids import MissionId
from procuregraph.domain.shared.money import USD, Money


class EvidencePlanningMode(StrEnum):
    """Explicit caller choice: buy fresh evidence or attempt reuse without spending."""

    PURCHASE_FRESH = "purchase_fresh"
    REUSE_PRIOR = "reuse_prior"


@dataclass(frozen=True)
class PlanEvidenceCommand:
    mission_id: MissionId
    estimated_audition_seconds: int
    mode: EvidencePlanningMode


@dataclass(frozen=True)
class PlanEvidenceResult:
    mission_id: MissionId
    plan: EvidencePlan
    reusable_evidence: ReusableEvidenceSet | None = None


@dataclass(frozen=True)
class PlanEvidence:
    """Buy evidence only while its expected decision value exceeds cost and delay."""

    uow: UnitOfWorkFactory
    clock: Clock
    provider_evidence: ProviderEvidenceQueriesPort
    reuse_policy: EvidenceReusePolicy

    async def execute(self, command: PlanEvidenceCommand) -> PlanEvidenceResult:
        async with self.uow() as uow:
            mandate = await uow.mandates.get_for_update(command.mission_id)
            offers = await uow.offers.for_mission(command.mission_id)
            now = self.clock.now()
            prices = sorted(offer.price.amount_minor for offer in offers)
            improvement = Money(prices[-1] - prices[0], USD) if len(prices) > 1 else Money.zero(USD)
            audition_cost = Money(sum(offer.audition_price.amount_minor for offer in offers), USD)
            current_evidence = await uow.auditions.for_mission(command.mission_id)
            reuse_requested = command.mode is EvidencePlanningMode.REUSE_PRIOR
            reusable = None
            if not current_evidence and reuse_requested:
                query = ReusableEvidenceQuery(
                    target_mission_id=command.mission_id,
                    profile=ProviderEvidenceProfile(
                        objective=mandate.objective,
                        quantity=mandate.quantity,
                        deadline_seconds=mandate.deadline_seconds,
                        provider_ids=tuple(
                            sorted(
                                (offer.provider_id for offer in offers),
                                key=str,
                            )
                        ),
                    ),
                    as_of=now,
                )
                reusable = self.reuse_policy.select(
                    query, await self.provider_evidence.candidates(query)
                )
            fresh = bool(current_evidence) or reusable is not None
            fits_deadline = command.estimated_audition_seconds <= mandate.deadline_seconds
            facts = EvidenceDecisionInput(
                expected_price_improvement=improvement,
                audition_cost=audition_cost,
                freshness=EvidenceFreshness.FRESH_ON_FILE
                if fresh
                else EvidenceFreshness.STALE_OR_MISSING,
                deadline_impact=DeadlineImpact.ACCEPTABLE
                if fits_deadline
                else DeadlineImpact.UNACCEPTABLE,
                audition_allowed=(
                    command.mode is EvidencePlanningMode.PURCHASE_FRESH
                    and mandate.pool_benchmark.is_positive
                ),
            )
            plan = decide_evidence_plan(facts)
            await uow.ledger_head.append(
                command.mission_id,
                EventDraft(
                    event_type="evidence.plan_decided",
                    occurred_at=now,
                    payload={
                        "decision": plan.decision.value,
                        "expected_price_improvement_minor": improvement.amount_minor,
                        "audition_cost_minor": audition_cost.amount_minor,
                        "freshness": facts.freshness.value,
                        "deadline_impact": facts.deadline_impact.value,
                        "audition_allowed": facts.audition_allowed,
                        "planning_mode": command.mode.value,
                        "reuse_requested": reuse_requested,
                        "reuse_provenance": _reuse_provenance(reusable, self.reuse_policy.max_age),
                    },
                ),
            )
            await uow.commit()
        return PlanEvidenceResult(
            mission_id=command.mission_id,
            plan=plan,
            reusable_evidence=reusable,
        )


def _reuse_provenance(evidence: ReusableEvidenceSet | None, max_age: timedelta) -> JsonValue:
    if evidence is None:
        return None
    return {
        "prior_mission_id": str(evidence.source_mission_id),
        "verification_event_seq": evidence.verification_event_seq,
        "max_age_seconds": int(max_age.total_seconds()),
        "audition_refs": [
            {
                "provider_id": str(item.provider_id),
                "audition_id": str(item.audition_id),
                "event_seq": item.source_event_seq,
                "evidence_class": item.evidence_class.value,
                "observed_at": item.observed_at.isoformat(),
            }
            for item in evidence.auditions
        ],
    }
