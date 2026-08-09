"""plan_evidence node: paid audition, verified reuse, and skip are distinct."""

from uuid import UUID

from procuregraph.application.ports.provider_evidence_queries import (
    AuditionEventProof,
    ProviderEvidenceCandidate,
    ProviderEvidenceCandidateSet,
    ProviderEvidenceProfile,
    VerificationEventProof,
)
from procuregraph.application.procurement.compile_mandate import CompileMandateCommand
from procuregraph.application.procurement.plan_evidence import EvidencePlanningMode
from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.shared.ids import MissionId, ProviderId, TaskId
from procuregraph.domain.shared.money import Money
from procuregraph.domain.shared.quality import BasisPoints
from procuregraph.infrastructure.graph.nodes.discover_providers import (
    make_discover_providers,
)
from procuregraph.infrastructure.graph.nodes.plan_evidence import make_plan_evidence
from tests.unit.application.conftest import demo_envelope
from tests.unit.infrastructure.graph.conftest import make_harness, mission_input


async def compile_mandate(harness, state) -> None:
    await harness.container.compile_mandate.execute(
        CompileMandateCommand(
            mission_id=MissionId(UUID(state["mission_id"])),
            nl_request="Process the persisted test mandate",
        )
    )


async def test_the_demo_facts_decide_run_audition() -> None:
    harness = make_harness()
    state = mission_input()
    await compile_mandate(harness, state)
    await make_discover_providers(harness.container)(state)
    update = await make_plan_evidence(harness.container)(state)
    assert update == {"evidence_plan_decision": "run_audition"}


async def test_a_no_audition_decision_is_a_typed_terminal() -> None:
    harness = make_harness()
    state = mission_input()
    await compile_mandate(harness, state)
    # No offers discovered: zero price spread => skip
    update = await make_plan_evidence(harness.container)(state)
    assert update["evidence_plan_decision"] == "skip"
    assert update["terminal_reason"] == "no_auditions_planned"


async def test_reuse_exposes_only_source_ids_and_is_not_terminal() -> None:
    harness = make_harness(
        envelope=demo_envelope(pool_benchmark_minor=0),
        evidence_planning_mode=EvidencePlanningMode.REUSE_PRIOR,
    )
    state = mission_input()
    await compile_mandate(harness, state)
    await make_discover_providers(harness.container)(state)
    prior_mission = MissionId(UUID("00000000-0000-0000-0000-00000000e003"))
    item = ProviderEvidenceCandidate(
        audition_id=UUID(int=1),
        source_task_id=TaskId(UUID(int=2)),
        provider_id=ProviderId("exactflow"),
        evidence_class=EvidenceClass.MEASURED_PRODUCTION,
        quality=BasisPoints(9800),
        latency_ms=900,
        cost=Money(5, "USD"),
        observed_at=harness.clock.now(),
        event_proof=AuditionEventProof(
            12,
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
        (ProviderId("budgetflow"), ProviderId("exactflow"), ProviderId("legacybatch")),
    )
    candidates = tuple(
        item
        if provider == "exactflow"
        else ProviderEvidenceCandidate(
            audition_id=UUID(int=index),
            source_task_id=TaskId(UUID(int=index + 10)),
            provider_id=ProviderId(provider),
            evidence_class=EvidenceClass.MEASURED_PRODUCTION,
            quality=BasisPoints(9800),
            latency_ms=900,
            cost=Money(5, "USD"),
            observed_at=harness.clock.now(),
            event_proof=AuditionEventProof(
                index + 20,
                harness.clock.now(),
                {
                    "provider_id": provider,
                    "evidence_class": "measured_production",
                    "quality_bp": 9800,
                    "latency_ms": 900,
                    "cost_minor": 5,
                },
            ),
        )
        for index, provider in enumerate(("budgetflow", "exactflow", "legacybatch"), start=3)
    )
    harness.provider_evidence.results.append(
        ProviderEvidenceCandidateSet(
            prior_mission,
            "completed",
            profile,
            profile.provider_ids,
            (VerificationEventProof(20, harness.clock.now()),),
            candidates,
        )
    )

    update = await make_plan_evidence(harness.container)(state)

    assert update == {
        "evidence_plan_decision": "reuse",
        "reused_evidence_source_mission_id": str(prior_mission),
        "reused_audition_ids_by_provider": {
            str(candidate.provider_id): str(candidate.audition_id) for candidate in candidates
        },
    }
