"""select_provider: the domain scorer decides; the decision is ledgered with its policy."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from uuid import UUID

from procuregraph.application.ports.auditions import AuditionEvidence
from procuregraph.application.ports.offers import ProviderOffer
from procuregraph.application.ports.provider_evidence_queries import (
    ProviderEvidenceProfile,
    ProviderEvidenceQueriesPort,
    ReusableAuditionEvidence,
    ReusableEvidenceQuery,
)
from procuregraph.application.ports.tasks import ProcurementTask, TaskKind
from procuregraph.application.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from procuregraph.application.procurement.evidence_reuse_policy import EvidenceReusePolicy
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.evidence.hashing import JsonValue
from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.scoring.policy_version import ScoringPolicyVersion
from procuregraph.domain.scoring.scorer import (
    CandidateScore,
    ScoringCandidate,
    ScoringOutcome,
    score,
)
from procuregraph.domain.scoring.terms import (
    CostTerm,
    DriftTerm,
    PurchasePriceTerm,
    RateCoefficient,
    RetryCostTerm,
    RiskTerm,
)
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.id_generator import IdGenerator
from procuregraph.domain.shared.ids import MissionId, OfferId, ProviderId, TaskId

type EvidenceItem = AuditionEvidence | ReusableAuditionEvidence
type EvidenceProvenance = dict[str, JsonValue]


@dataclass(frozen=True)
class SelectionScoringConfig:
    """The versioned scoring-policy coefficients, provenance-labeled."""

    policy: ScoringPolicyVersion
    drift_by_class: Mapping[EvidenceClass, RateCoefficient]
    retry_by_provider: Mapping[ProviderId, RateCoefficient] = field(default_factory=dict)


@dataclass(frozen=True)
class SelectProviderCommand:
    mission_id: MissionId
    config: SelectionScoringConfig
    reused_source_mission_id: MissionId | None = None
    reused_audition_ids: tuple[UUID, ...] = ()


@dataclass(frozen=True)
class SelectProviderResult:
    mission_id: MissionId
    outcome: ScoringOutcome
    purchase_task_id: TaskId | None


@dataclass(frozen=True)
class SelectProvider:
    """Floor-reject first, then risk-adjusted cost; every term ledgered numerically."""

    uow: UnitOfWorkFactory
    ids: IdGenerator
    clock: Clock
    provider_evidence: ProviderEvidenceQueriesPort
    reuse_policy: EvidenceReusePolicy

    async def execute(self, command: SelectProviderCommand) -> SelectProviderResult:
        async with self.uow() as uow:
            mandate = await uow.mandates.get_for_update(command.mission_id)
            offers = {offer.id: offer for offer in await uow.offers.for_mission(command.mission_id)}
            offers_by_provider = {offer.provider_id: offer for offer in offers.values()}
            current_evidence = await uow.auditions.for_mission(command.mission_id)
            reusable = None
            if not current_evidence and command.reused_source_mission_id is not None:
                query = ReusableEvidenceQuery(
                    target_mission_id=command.mission_id,
                    profile=ProviderEvidenceProfile(
                        objective=mandate.objective,
                        quantity=mandate.quantity,
                        deadline_seconds=mandate.deadline_seconds,
                        provider_ids=tuple(sorted(offers_by_provider, key=str)),
                    ),
                    as_of=self.clock.now(),
                    source_mission_id=command.reused_source_mission_id,
                    audition_ids=command.reused_audition_ids,
                )
                reusable = self.reuse_policy.select(
                    query, await self.provider_evidence.candidates(query)
                )
            if current_evidence:
                candidates = [
                    self._candidate(command.config, offers[item.offer_id], item)
                    for item in current_evidence
                    if item.offer_id in offers
                ]
                evidence_sources = {
                    item.provider_id: _current_evidence_provenance(item)
                    for item in current_evidence
                    if item.offer_id in offers
                }
            else:
                reused_evidence = reusable.auditions if reusable is not None else ()
                candidates = [
                    self._candidate(command.config, offers_by_provider[item.provider_id], item)
                    for item in reused_evidence
                    if item.provider_id in offers_by_provider
                ]
                evidence_sources = {
                    item.provider_id: _reused_evidence_provenance(item)
                    for item in reused_evidence
                    if item.provider_id in offers_by_provider
                }
            outcome = score(candidates, mandate.minimum_quality, command.config.policy)
            purchase_task_id: TaskId | None = None
            if outcome.winner is not None:
                purchase_task_id = await self._record_selection(
                    uow,
                    command,
                    outcome.winner,
                    evidence_sources.get(outcome.winner.provider_id),
                )
            now = self.clock.now()
            # A floor rejection is an audition verdict, not a selection detail: the
            # UI marks the provider's audition card rejected the moment it happens.
            for rejection in outcome.rejected:
                await uow.ledger_head.append(
                    command.mission_id,
                    EventDraft(
                        event_type="audition.rejected",
                        occurred_at=now,
                        payload={
                            "provider_id": str(rejection.provider_id),
                            "quality_bp": rejection.measured_quality.value,
                            "minimum_quality_bp": rejection.floor.value,
                        },
                    ),
                )
            await uow.ledger_head.append(
                command.mission_id,
                EventDraft(
                    event_type="selection.completed"
                    if outcome.winner is not None
                    else "selection.failed",
                    occurred_at=now,
                    task_id=purchase_task_id,
                    payload=_selection_payload(outcome, offers, evidence_sources),
                ),
            )
            await uow.commit()
        return SelectProviderResult(
            mission_id=command.mission_id,
            outcome=outcome,
            purchase_task_id=purchase_task_id,
        )

    def _candidate(
        self,
        config: SelectionScoringConfig,
        offer: ProviderOffer,
        item: EvidenceItem,
    ) -> ScoringCandidate:
        risk_terms: list[RiskTerm] = []
        drift = config.drift_by_class.get(item.evidence_class)
        if drift is not None:
            risk_terms.append(DriftTerm(rate=drift, base_price=offer.price))
        retry = config.retry_by_provider.get(item.provider_id)
        if retry is not None:
            risk_terms.append(RetryCostTerm(probability=retry, retry_price=offer.price))
        return ScoringCandidate(
            provider_id=item.provider_id,
            offer_id=offer.id,
            measured_quality=item.quality,
            evidence_class=item.evidence_class,
            purchase_price=PurchasePriceTerm(price=offer.price),
            risk_terms=tuple(risk_terms),
        )

    async def _record_selection(
        self,
        uow: UnitOfWork,
        command: SelectProviderCommand,
        winner: CandidateScore,
        evidence_provenance: EvidenceProvenance | None,
    ) -> TaskId:
        await uow.offers.mark_selected(
            command.mission_id,
            winner.offer_id,
            scoring_policy_version=command.config.policy.version,
            scoring_policy_hash=command.config.policy.content_hash,
            term_breakdown=_candidate_breakdown(winner, evidence_provenance),
        )
        task = ProcurementTask(
            id=TaskId(self.ids.new_id()),
            mission_id=command.mission_id,
            kind=TaskKind.PURCHASE,
            provider_id=winner.provider_id,
        )
        await uow.tasks.add(task)
        return task.id


def _selection_payload(
    outcome: ScoringOutcome,
    offers: Mapping[OfferId, ProviderOffer],
    evidence_sources: Mapping[ProviderId, EvidenceProvenance],
) -> dict[str, JsonValue]:
    winner_offer_id = outcome.winner.offer_id if outcome.winner is not None else None

    def _price_minor(offer_id: OfferId) -> int:
        offer = offers.get(offer_id)
        return offer.price.amount_minor if offer is not None else 0

    # `offers` is the public, UI-facing view: every scored candidate in rank order
    # followed by every floor rejection, each carrying its own decision.
    public_offers: list[JsonValue] = [
        {
            "provider_id": str(entry.provider_id),
            "decision": "selected" if entry.offer_id == winner_offer_id else "valid",
            "price_minor": _price_minor(entry.offer_id),
            "risk_adjusted_cost_minor": entry.risk_adjusted_cost.amount_minor,
            "terms": [_term_payload(term) for term in entry.terms],
            "evidence_provenance": evidence_sources.get(entry.provider_id),
        }
        for entry in outcome.ranked
    ]
    public_offers.extend(
        {
            "provider_id": str(rejection.provider_id),
            "decision": "rejected",
            "price_minor": _price_minor(rejection.offer_id),
            "risk_adjusted_cost_minor": None,
            "terms": [],
            "evidence_provenance": evidence_sources.get(rejection.provider_id),
        }
        for rejection in outcome.rejected
    )
    ranked: list[JsonValue] = [
        {
            "provider_id": str(entry.provider_id),
            "risk_adjusted_cost_minor": entry.risk_adjusted_cost.amount_minor,
            "evidence_class": entry.evidence_class.value,
            "terms": [_term_payload(term) for term in entry.terms],
            "evidence_provenance": evidence_sources.get(entry.provider_id),
        }
        for entry in outcome.ranked
    ]
    rejected: list[JsonValue] = [
        {
            "provider_id": str(rejection.provider_id),
            "measured_quality_bp": rejection.measured_quality.value,
            "floor_bp": rejection.floor.value,
            "evidence_provenance": evidence_sources.get(rejection.provider_id),
        }
        for rejection in outcome.rejected
    ]
    return {
        "scoring_policy_version": outcome.policy.version,
        "scoring_policy_hash": outcome.policy.content_hash,
        "winner_provider_id": str(outcome.winner.provider_id) if outcome.winner else None,
        "selected_provider_id": str(outcome.winner.provider_id) if outcome.winner else None,
        "offers": public_offers,
        "ranked": ranked,
        "floor_rejected": rejected,
        "evidence_sources": [
            dict(evidence_sources[provider_id]) for provider_id in sorted(evidence_sources, key=str)
        ],
    }


def _current_evidence_provenance(item: AuditionEvidence) -> EvidenceProvenance:
    return {
        "origin": "current_mission",
        "source_mission_id": str(item.mission_id),
        "source_audition_id": str(item.id),
        "source_event_seq": None,
    }


def _reused_evidence_provenance(item: ReusableAuditionEvidence) -> EvidenceProvenance:
    return {
        "origin": "reused_prior_mission",
        "source_mission_id": str(item.source_mission_id),
        "source_audition_id": str(item.audition_id),
        "source_event_seq": item.source_event_seq,
    }


def _term_payload(term: CostTerm) -> dict[str, JsonValue]:
    payload: dict[str, JsonValue] = {
        "name": term.name,
        "amount_minor": term.amount().amount_minor,
    }
    if isinstance(term, DriftTerm):
        payload["rate_bp"] = term.rate.rate.value
        payload["provenance"] = term.rate.provenance.value
    elif isinstance(term, RetryCostTerm):
        payload["probability_bp"] = term.probability.rate.value
        payload["provenance"] = term.probability.provenance.value
    return payload


def _candidate_breakdown(
    candidate: CandidateScore,
    evidence_provenance: EvidenceProvenance | None,
) -> dict[str, JsonValue]:
    """Persist the winning math together with the exact evidence source it consumed."""
    return {
        "provider_id": str(candidate.provider_id),
        "evidence_class": candidate.evidence_class.value,
        "risk_adjusted_cost_minor": candidate.risk_adjusted_cost.amount_minor,
        "terms": [_term_payload(term) for term in candidate.terms],
        "evidence_provenance": evidence_provenance,
    }
