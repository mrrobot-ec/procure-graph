"""assess_quorum node: proceed or the two typed shortfall terminals."""

import dataclasses
from uuid import UUID

from procuregraph.application.ports.records import AuditionEvidence
from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.shared.ids import MissionId, OfferId, ProviderId, TaskId
from procuregraph.domain.shared.money import Money
from procuregraph.domain.shared.quality import BasisPoints
from procuregraph.infrastructure.graph.nodes.assess_quorum import make_assess_quorum
from procuregraph.infrastructure.graph.nodes.compile_mandate import make_compile_mandate
from tests.unit.infrastructure.graph.conftest import make_harness, mission_input


async def test_zero_evidence_is_all_auditions_failed() -> None:
    harness = make_harness()
    await make_compile_mandate(harness.container)(mission_input())
    update = await make_assess_quorum(harness.container)(mission_input())
    assert update == {"quorum_proceed": False, "terminal_reason": "all_auditions_failed"}


async def test_partial_evidence_is_insufficient_evidence() -> None:
    harness = make_harness()
    await make_compile_mandate(harness.container)(mission_input())
    config = dataclasses.replace(harness.container.config, minimum_evidence=1)
    harness.container = dataclasses.replace(harness.container, config=config)
    # one evidence row via a real audition would need offers; fake directly:
    harness.container = dataclasses.replace(
        harness.container, config=dataclasses.replace(config, minimum_evidence=2)
    )
    harness.stores.auditions.append(
        AuditionEvidence(
            id=UUID(int=1),
            mission_id=MissionId(UUID(mission_input()["mission_id"])),
            task_id=TaskId(UUID(int=2)),
            provider_id=ProviderId("exactflow"),
            offer_id=OfferId(UUID(int=3)),
            evidence_class=EvidenceClass.MEASURED_PRODUCTION,
            quality=BasisPoints(9800),
            latency_ms=900,
            cost=Money(5, "USD"),
        )
    )
    update = await make_assess_quorum(harness.container)(mission_input())
    assert update == {"quorum_proceed": False, "terminal_reason": "insufficient_evidence"}


async def test_enough_evidence_proceeds() -> None:
    harness = make_harness()
    await make_compile_mandate(harness.container)(mission_input())
    config = dataclasses.replace(harness.container.config, minimum_evidence=0)
    harness.container = dataclasses.replace(harness.container, config=config)
    update = await make_assess_quorum(harness.container)(mission_input())
    assert update == {"quorum_proceed": True}
