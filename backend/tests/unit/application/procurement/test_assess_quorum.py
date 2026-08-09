"""assess_quorum: enough surviving evidence, or a typed halt."""

from uuid import UUID

import pytest

from procuregraph.application.ports.records import AuditionEvidence
from procuregraph.application.procurement.assess_quorum import (
    AssessQuorum,
    AssessQuorumCommand,
)
from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.shared.ids import TaskId
from procuregraph.domain.shared.money import Money
from procuregraph.domain.shared.quality import BasisPoints
from tests.unit.application.conftest import LEGACYBATCH_OFFER, MISSION
from tests.unit.application.fakes import FixedClock, Stores, uow_factory


def evidence(uid: int) -> AuditionEvidence:
    return AuditionEvidence(
        id=UUID(int=uid),
        mission_id=MISSION,
        task_id=TaskId(UUID(int=uid + 100)),
        provider_id=next(iter([f"provider-{uid}"])),  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
        offer_id=LEGACYBATCH_OFFER,
        evidence_class=EvidenceClass.MEASURED_PRODUCTION,
        quality=BasisPoints(9600),
        latency_ms=900,
        cost=Money(5, "USD"),
    )


def make_handler(stores: Stores) -> AssessQuorum:
    return AssessQuorum(uow=uow_factory(stores), clock=FixedClock())


@pytest.mark.usefixtures("mission")
async def test_enough_evidence_proceeds(stores: Stores) -> None:
    stores.auditions.extend([evidence(1), evidence(2)])
    assessment = await make_handler(stores).execute(AssessQuorumCommand(mission_id=MISSION))
    assert assessment.proceed
    assert assessment.evidence_count == 2
    assert stores.ledger_types(MISSION) == ["quorum.assessed"]


@pytest.mark.usefixtures("mission")
async def test_one_failed_audition_with_quorum_still_selects(stores: Stores) -> None:
    stores.auditions.extend([evidence(1), evidence(2)])
    assessment = await make_handler(stores).execute(
        AssessQuorumCommand(mission_id=MISSION, minimum_evidence=2)
    )
    assert assessment.proceed


@pytest.mark.usefixtures("mission")
async def test_too_little_evidence_halts(stores: Stores) -> None:
    stores.auditions.append(evidence(1))
    assessment = await make_handler(stores).execute(
        AssessQuorumCommand(mission_id=MISSION, minimum_evidence=2)
    )
    assert not assessment.proceed
    assert assessment.minimum_evidence == 2
