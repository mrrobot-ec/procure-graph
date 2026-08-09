"""plan_evidence: repo facts feed the deterministic beat-2 decision."""

from datetime import timedelta
from uuid import UUID

import pytest

from procuregraph.application.ports.provider_evidence_queries import (
    AuditionEventProof,
    ProviderEvidenceCandidate,
    ProviderEvidenceCandidateSet,
    ProviderEvidenceProfile,
    ReusableAuditionEvidence,
    ReusableEvidenceSet,
    VerificationEventProof,
)
from procuregraph.application.ports.records import AuditionEvidence
from procuregraph.application.procurement.evidence_reuse_policy import EvidenceReusePolicy
from procuregraph.application.procurement.plan_evidence import (
    EvidencePlanningMode,
    PlanEvidence,
    PlanEvidenceCommand,
)
from procuregraph.domain.mandate.evidence_plan import (
    DeadlineImpact,
    EvidenceFreshness,
    EvidencePlanDecision,
)
from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.shared.ids import MissionId, ProviderId, TaskId
from procuregraph.domain.shared.money import Money
from procuregraph.domain.shared.quality import BasisPoints
from tests.unit.application.conftest import (
    LEGACYBATCH_OFFER,
    MISSION,
    SeededMission,
)
from tests.unit.application.fakes import (
    FIXED_INSTANT,
    FakeProviderEvidenceQueries,
    FixedClock,
    Stores,
    uow_factory,
)

PRIOR_MISSION = MissionId(UUID("00000000-0000-0000-0000-00000000e001"))


def make_handler(
    stores: Stores, provider_evidence: FakeProviderEvidenceQueries | None = None
) -> PlanEvidence:
    return PlanEvidence(
        uow=uow_factory(stores),
        clock=FixedClock(),
        provider_evidence=provider_evidence or FakeProviderEvidenceQueries(),
        reuse_policy=EvidenceReusePolicy(),
    )


def reusable_evidence() -> ReusableEvidenceSet:
    rows = tuple(
        ReusableAuditionEvidence(
            audition_id=UUID(int=index),
            source_mission_id=PRIOR_MISSION,
            source_task_id=TaskId(UUID(int=index + 100)),
            provider_id=ProviderId(provider_id),
            evidence_class=evidence_class,
            quality=BasisPoints(quality),
            latency_ms=900,
            cost=Money(5, "USD"),
            observed_at=FIXED_INSTANT - timedelta(hours=1),
            source_event_seq=index + 10,
        )
        for index, (provider_id, evidence_class, quality) in enumerate(
            (
                ("budgetflow", EvidenceClass.MEASURED_PRODUCTION, 8900),
                ("exactflow", EvidenceClass.MEASURED_PRODUCTION, 9800),
                ("legacybatch", EvidenceClass.MEASURED_TRIAL, 9600),
            ),
            start=1,
        )
    )
    return ReusableEvidenceSet(PRIOR_MISSION, 77, rows)


def candidate_evidence() -> ProviderEvidenceCandidateSet:
    reusable = reusable_evidence()
    providers = tuple(item.provider_id for item in reusable.auditions)
    return ProviderEvidenceCandidateSet(
        source_mission_id=PRIOR_MISSION,
        source_status="completed",
        profile=ProviderEvidenceProfile("process_support_ticket_batch", 1000, 300, providers),
        source_provider_ids=providers,
        verifications=(VerificationEventProof(77, FIXED_INSTANT),),
        auditions=tuple(
            ProviderEvidenceCandidate(
                audition_id=item.audition_id,
                source_task_id=item.source_task_id,
                provider_id=item.provider_id,
                evidence_class=item.evidence_class,
                quality=item.quality,
                latency_ms=item.latency_ms,
                cost=item.cost,
                observed_at=item.observed_at,
                event_proof=AuditionEventProof(
                    item.source_event_seq,
                    item.observed_at,
                    {
                        "provider_id": str(item.provider_id),
                        "evidence_class": item.evidence_class.value,
                        "quality_bp": item.quality.value,
                        "latency_ms": item.latency_ms,
                        "cost_minor": item.cost.amount_minor,
                    },
                ),
            )
            for item in reusable.auditions
        ),
    )


def command(
    estimated_audition_seconds: int = 30,
    mode: EvidencePlanningMode = EvidencePlanningMode.PURCHASE_FRESH,
) -> PlanEvidenceCommand:
    return PlanEvidenceCommand(
        mission_id=MISSION,
        estimated_audition_seconds=estimated_audition_seconds,
        mode=mode,
    )


@pytest.mark.usefixtures("mission")
async def test_the_demo_beat_price_spread_dwarfs_audition_cost_so_run_audition(
    stores: Stores,
) -> None:
    plan = (await make_handler(stores).execute(command())).plan
    assert plan.decision is EvidencePlanDecision.RUN_AUDITION
    assert plan.facts.expected_price_improvement == Money(1400, "USD")
    assert plan.facts.audition_cost == Money(7, "USD")
    assert stores.ledger_types(MISSION) == ["evidence.plan_decided"]


@pytest.mark.usefixtures("mission")
async def test_locked_demo_does_not_reuse_cross_mission_evidence(stores: Stores) -> None:
    query = FakeProviderEvidenceQueries((candidate_evidence(),))
    plan = (await make_handler(stores, query).execute(command())).plan
    assert plan.decision is EvidencePlanDecision.RUN_AUDITION
    assert query.queries == []


@pytest.mark.usefixtures("mission")
async def test_fresh_evidence_on_file_means_reuse(stores: Stores) -> None:
    stores.auditions.append(
        AuditionEvidence(
            id=UUID(int=1),
            mission_id=MISSION,
            task_id=TaskId(UUID(int=2)),
            provider_id=next(iter(stores.offers.values())).provider_id,
            offer_id=LEGACYBATCH_OFFER,
            evidence_class=EvidenceClass.MEASURED_TRIAL,
            quality=BasisPoints(9600),
            latency_ms=1000,
            cost=Money(0, "USD"),
        )
    )
    plan = (await make_handler(stores).execute(command())).plan
    assert plan.decision is EvidencePlanDecision.REUSE
    assert plan.facts.freshness is EvidenceFreshness.FRESH_ON_FILE


async def test_explicit_reuse_mode_reuses_a_complete_verified_prior_mission(
    stores: Stores, mission: SeededMission
) -> None:
    del mission
    query = FakeProviderEvidenceQueries((candidate_evidence(),))
    result = await make_handler(stores, query).execute(
        command(mode=EvidencePlanningMode.REUSE_PRIOR)
    )

    assert result.plan.decision is EvidencePlanDecision.REUSE
    assert result.reusable_evidence == reusable_evidence()
    assert len(query.queries) == 1
    payload = stores.chained_events[MISSION][-1].envelope.payload
    assert payload["planning_mode"] == "reuse_prior"
    assert payload["reuse_requested"] is True
    assert payload["reuse_provenance"] == {
        "prior_mission_id": str(PRIOR_MISSION),
        "verification_event_seq": 77,
        "max_age_seconds": 86_400,
        "audition_refs": [
            {
                "provider_id": str(item.provider_id),
                "audition_id": str(item.audition_id),
                "event_seq": item.source_event_seq,
                "evidence_class": item.evidence_class.value,
                "observed_at": item.observed_at.isoformat(),
            }
            for item in reusable_evidence().auditions
        ],
    }


async def test_reuse_mode_without_verified_memory_skips_instead_of_spending(
    stores: Stores, mission: SeededMission
) -> None:
    del mission
    result = await make_handler(stores).execute(command(mode=EvidencePlanningMode.REUSE_PRIOR))
    assert result.plan.decision is EvidencePlanDecision.SKIP
    assert result.plan.facts.audition_allowed is False


async def test_zero_benchmark_is_not_a_hidden_reuse_switch(
    stores: Stores, mission: SeededMission
) -> None:
    mission.mandate.pool_benchmark = Money(0, "USD")
    query = FakeProviderEvidenceQueries((candidate_evidence(),))

    result = await make_handler(stores, query).execute(command())

    assert result.plan.decision is EvidencePlanDecision.SKIP
    assert query.queries == []
    payload = stores.chained_events[MISSION][-1].envelope.payload
    assert payload["planning_mode"] == "purchase_fresh"
    assert payload["reuse_requested"] is False


@pytest.mark.usefixtures("mission")
async def test_an_audition_that_cannot_fit_the_deadline_means_skip(stores: Stores) -> None:
    plan = (await make_handler(stores).execute(command(1000))).plan
    assert plan.decision is EvidencePlanDecision.SKIP
    assert plan.facts.deadline_impact is DeadlineImpact.UNACCEPTABLE


@pytest.mark.usefixtures("mission")
async def test_a_single_offer_has_no_price_spread_so_skip(stores: Stores) -> None:
    keep = stores.offers[LEGACYBATCH_OFFER]
    stores.offers.clear()
    stores.offers[keep.id] = keep
    plan = (await make_handler(stores).execute(command())).plan
    assert plan.decision is EvidencePlanDecision.SKIP
    assert plan.facts.expected_price_improvement == Money(0, "USD")
