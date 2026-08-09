"""select_provider node: winner mapping and the no-feasible-provider terminal."""

from uuid import UUID

from procuregraph.application.ports.provider_evidence_queries import (
    AuditionEventProof,
    ProviderEvidenceCandidate,
    ProviderEvidenceCandidateSet,
    ProviderEvidenceProfile,
    VerificationEventProof,
)
from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.shared.ids import MissionId, ProviderId, TaskId
from procuregraph.domain.shared.money import Money
from procuregraph.domain.shared.quality import BasisPoints
from procuregraph.infrastructure.graph.nodes.compile_mandate import make_compile_mandate
from procuregraph.infrastructure.graph.nodes.discover_providers import make_discover_providers
from procuregraph.infrastructure.graph.nodes.select_provider import make_select_provider
from tests.unit.infrastructure.graph.conftest import CANDIDATES, make_harness, mission_input


async def test_no_evidence_means_no_feasible_provider() -> None:
    harness = make_harness()
    await make_compile_mandate(harness.container)(mission_input())
    update = await make_select_provider(harness.container)(mission_input())
    assert update == {
        "selected_offer_id": None,
        "terminal_reason": "no_feasible_provider",
    }


async def test_reused_source_ids_are_pinned_when_selecting_current_offer() -> None:
    harness = make_harness(candidates=(CANDIDATES[0],))
    state = mission_input()
    await make_compile_mandate(harness.container)(state)
    offers = await make_discover_providers(harness.container)(state)
    prior_mission = MissionId(UUID("00000000-0000-0000-0000-00000000e004"))
    item = ProviderEvidenceCandidate(
        audition_id=UUID(int=5),
        source_task_id=TaskId(UUID(int=6)),
        provider_id=ProviderId("exactflow"),
        evidence_class=EvidenceClass.MEASURED_PRODUCTION,
        quality=BasisPoints(9800),
        latency_ms=900,
        cost=Money(5, "USD"),
        observed_at=harness.clock.now(),
        event_proof=AuditionEventProof(
            15,
            harness.clock.now(),
            {
                "provider_id": "exactflow",
                "evidence_class": "measured_production",
                "quality_bp": 9800,
                "latency_ms": 900,
                "cost_minor": 5,
            },
        ),
    )
    profile = ProviderEvidenceProfile(
        "process_support_ticket_batch",
        1000,
        300,
        (ProviderId("exactflow"),),
    )
    harness.provider_evidence.results.append(
        ProviderEvidenceCandidateSet(
            prior_mission,
            "completed",
            profile,
            profile.provider_ids,
            (VerificationEventProof(22, harness.clock.now()),),
            (item,),
        )
    )
    state.update(offers)
    state["reused_evidence_source_mission_id"] = str(prior_mission)
    state["reused_audition_ids_by_provider"] = {"exactflow": str(item.audition_id)}

    update = await make_select_provider(harness.container)(state)

    selected = next(
        offer for offer in harness.stores.offers.values() if offer.provider_id == "exactflow"
    )
    assert update["selected_offer_id"] == str(selected.id)
    assert harness.provider_evidence.queries[0].audition_ids == (item.audition_id,)
