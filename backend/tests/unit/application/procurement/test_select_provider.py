"""select_provider: the domain scorer decides; the ledger carries the full math."""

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
from procuregraph.application.ports.records import AuditionEvidence, TaskKind
from procuregraph.application.procurement.evidence_reuse_policy import EvidenceReusePolicy
from procuregraph.application.procurement.select_provider import (
    SelectionScoringConfig,
    SelectProvider,
    SelectProviderCommand,
)
from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.scoring.policy_version import ScoringPolicyVersion
from procuregraph.domain.scoring.terms import Provenance, RateCoefficient
from procuregraph.domain.shared.ids import MissionId, ProviderId, TaskId
from procuregraph.domain.shared.money import Money
from procuregraph.domain.shared.quality import BasisPoints
from tests.unit.application.conftest import (
    BUDGETFLOW_OFFER,
    EXACTFLOW_OFFER,
    LEGACYBATCH_OFFER,
    MISSION,
)
from tests.unit.application.fakes import (
    FIXED_INSTANT,
    FakeProviderEvidenceQueries,
    FixedClock,
    SequentialIds,
    Stores,
    uow_factory,
)

POLICY = ScoringPolicyVersion(version="scoring-v1", content_hash="sha256:scoring")
PRIOR_MISSION = MissionId(UUID("00000000-0000-0000-0000-00000000e002"))

CONFIG = SelectionScoringConfig(
    policy=POLICY,
    drift_by_class={
        EvidenceClass.MEASURED_TRIAL: RateCoefficient(
            BasisPoints(250), Provenance.COLD_START_DEFAULT
        ),
        EvidenceClass.PROVIDER_CLAIM: RateCoefficient(
            BasisPoints(1000), Provenance.COLD_START_DEFAULT
        ),
    },
    retry_by_provider={
        ProviderId("exactflow"): RateCoefficient(
            BasisPoints(200), Provenance.HISTORICAL_VERIFIED_OUTCOMES
        )
    },
)


def evidence(
    uid: int, offer_id: object, provider: str, quality: int, evidence_class: EvidenceClass
) -> AuditionEvidence:
    return AuditionEvidence(
        id=UUID(int=uid),
        mission_id=MISSION,
        task_id=TaskId(UUID(int=uid + 200)),
        provider_id=ProviderId(provider),
        offer_id=offer_id,  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
        evidence_class=evidence_class,
        quality=BasisPoints(quality),
        latency_ms=900,
        cost=Money(5, "USD"),
    )


def seed_tournament(stores: Stores) -> None:
    stores.tasks.clear()
    stores.selected_offer.clear()
    stores.auditions.extend(
        [
            evidence(1, EXACTFLOW_OFFER, "exactflow", 9800, EvidenceClass.MEASURED_PRODUCTION),
            evidence(2, BUDGETFLOW_OFFER, "budgetflow", 8900, EvidenceClass.MEASURED_PRODUCTION),
            evidence(3, LEGACYBATCH_OFFER, "legacybatch", 9600, EvidenceClass.MEASURED_TRIAL),
        ]
    )


def make_handler(
    stores: Stores, provider_evidence: FakeProviderEvidenceQueries | None = None
) -> SelectProvider:
    return SelectProvider(
        uow=uow_factory(stores),
        ids=SequentialIds(0x2000),
        clock=FixedClock(),
        provider_evidence=provider_evidence or FakeProviderEvidenceQueries(),
        reuse_policy=EvidenceReusePolicy(),
    )


def reusable_tournament() -> ReusableEvidenceSet:
    rows = tuple(
        ReusableAuditionEvidence(
            audition_id=UUID(int=index),
            source_mission_id=PRIOR_MISSION,
            source_task_id=TaskId(UUID(int=index + 300)),
            provider_id=ProviderId(provider),
            evidence_class=evidence_class,
            quality=BasisPoints(quality),
            latency_ms=900,
            cost=Money(5, "USD"),
            observed_at=FIXED_INSTANT - timedelta(hours=1),
            source_event_seq=index + 20,
        )
        for index, (provider, evidence_class, quality) in enumerate(
            (
                ("budgetflow", EvidenceClass.MEASURED_PRODUCTION, 8900),
                ("exactflow", EvidenceClass.MEASURED_PRODUCTION, 9800),
                ("legacybatch", EvidenceClass.MEASURED_TRIAL, 9600),
            ),
            start=1,
        )
    )
    return ReusableEvidenceSet(PRIOR_MISSION, 88, rows)


def candidate_tournament() -> ProviderEvidenceCandidateSet:
    reusable = reusable_tournament()
    providers = tuple(item.provider_id for item in reusable.auditions)
    return ProviderEvidenceCandidateSet(
        source_mission_id=PRIOR_MISSION,
        source_status="completed",
        profile=ProviderEvidenceProfile("process_support_ticket_batch", 1000, 300, providers),
        source_provider_ids=providers,
        verifications=(VerificationEventProof(88, FIXED_INSTANT),),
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


@pytest.mark.usefixtures("mission")
async def test_the_demo_tournament_selects_legacybatch_and_records_everything(
    stores: Stores,
) -> None:
    seed_tournament(stores)
    result = await make_handler(stores).execute(
        SelectProviderCommand(mission_id=MISSION, config=CONFIG)
    )
    winner = result.outcome.winner
    assert winner is not None
    assert winner.provider_id == "legacybatch"
    assert winner.risk_adjusted_cost == Money(1230, "USD")
    assert stores.selected_offer[MISSION] == LEGACYBATCH_OFFER
    (task,) = [t for t in stores.tasks.values() if t.kind is TaskKind.PURCHASE]
    assert task.provider_id == "legacybatch"
    assert result.purchase_task_id == task.id
    rejected, event = stores.chained_events[MISSION]
    assert rejected.envelope.event_type == "audition.rejected"
    assert rejected.envelope.payload == {
        "provider_id": "budgetflow",
        "quality_bp": 8900,
        "minimum_quality_bp": 9500,
    }
    assert event.envelope.event_type == "selection.completed"
    payload = event.envelope.payload
    assert payload["scoring_policy_version"] == "scoring-v1"
    assert payload["scoring_policy_hash"] == "sha256:scoring"
    assert payload["winner_provider_id"] == "legacybatch"
    ranked = payload["ranked"]
    assert isinstance(ranked, list)
    winner_terms = ranked[0]["terms"]  # type: ignore[index, call-overload]  # fixture guarantees the asserted mapping shape
    assert winner_terms[0] == {"name": "purchase_price", "amount_minor": 1200}
    assert winner_terms[1]["name"] == "trial_to_production_drift"
    assert winner_terms[1]["provenance"] == "cold_start_default"
    rejected = payload["floor_rejected"]
    assert isinstance(rejected, list)
    assert rejected[0]["provider_id"] == "budgetflow"  # type: ignore[index, call-overload]  # fixture guarantees the asserted mapping shape


@pytest.mark.usefixtures("mission")
async def test_the_incumbent_retry_term_carries_historical_provenance(stores: Stores) -> None:
    seed_tournament(stores)
    result = await make_handler(stores).execute(
        SelectProviderCommand(mission_id=MISSION, config=CONFIG)
    )
    exactflow = next(entry for entry in result.outcome.ranked if entry.provider_id == "exactflow")
    assert exactflow.risk_adjusted_cost == Money(1836, "USD")


@pytest.mark.usefixtures("mission")
async def test_reused_evidence_scores_current_offers_and_labels_source_provenance(
    stores: Stores,
) -> None:
    stores.tasks.clear()
    stores.selected_offer.clear()
    reusable = reusable_tournament()
    query = FakeProviderEvidenceQueries((candidate_tournament(),))
    result = await make_handler(stores, query).execute(
        SelectProviderCommand(
            mission_id=MISSION,
            config=CONFIG,
            reused_source_mission_id=PRIOR_MISSION,
            reused_audition_ids=tuple(item.audition_id for item in reusable.auditions),
        )
    )

    assert result.outcome.winner is not None
    assert result.outcome.winner.provider_id == "legacybatch"
    assert result.outcome.winner.offer_id == LEGACYBATCH_OFFER
    assert stores.selected_offer[MISSION] == LEGACYBATCH_OFFER
    stored = stores.selection_breakdowns[MISSION]
    assert stored["scoring_policy_version"] == "scoring-v1"
    assert stored["scoring_policy_hash"] == "sha256:scoring"
    breakdown = stored["term_breakdown"]
    assert isinstance(breakdown, dict)
    assert breakdown["provider_id"] == "legacybatch"
    assert breakdown["evidence_provenance"] == {
        "origin": "reused_prior_mission",
        "source_mission_id": str(PRIOR_MISSION),
        "source_audition_id": str(reusable.auditions[2].audition_id),
        "source_event_seq": reusable.auditions[2].source_event_seq,
    }
    assert query.queries[0].source_mission_id == PRIOR_MISSION
    event = stores.chained_events[MISSION][-1].envelope
    assert event.event_type == "selection.completed"
    sources = event.payload["evidence_sources"]
    assert isinstance(sources, list)
    assert all(source["origin"] == "reused_prior_mission" for source in sources)  # type: ignore[index]
    assert {source["source_event_seq"] for source in sources} == {21, 22, 23}  # type: ignore[index]


@pytest.mark.usefixtures("mission")
async def test_no_evidence_means_no_winner_and_a_selection_failed_event(stores: Stores) -> None:
    stores.tasks.clear()
    stores.selected_offer.clear()
    result = await make_handler(stores).execute(
        SelectProviderCommand(mission_id=MISSION, config=CONFIG)
    )
    assert result.outcome.winner is None
    assert result.purchase_task_id is None
    assert stores.ledger_types(MISSION) == ["selection.failed"]
    assert stores.selected_offer == {}


@pytest.mark.usefixtures("mission")
async def test_evidence_for_an_unknown_offer_is_ignored(stores: Stores) -> None:
    seed_tournament(stores)
    stores.auditions.append(
        evidence(9, UUID(int=0x999), "ghost", 9900, EvidenceClass.MEASURED_PRODUCTION)
    )
    result = await make_handler(stores).execute(
        SelectProviderCommand(mission_id=MISSION, config=CONFIG)
    )
    assert all(entry.provider_id != "ghost" for entry in result.outcome.ranked)
