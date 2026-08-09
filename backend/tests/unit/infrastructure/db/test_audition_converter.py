from procuregraph.application.ports.records import AuditionEvidence
from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.shared.ids import AttemptId, TaskId
from procuregraph.domain.shared.money import Money
from procuregraph.domain.shared.quality import BasisPoints
from procuregraph.infrastructure.db import audition_converter
from tests.unit.infrastructure.db.conftest import offer, uid


def test_audition_round_trip_with_and_without_attempt() -> None:
    offer_value = offer()
    source = AuditionEvidence(
        id=uid(50),
        mission_id=offer_value.mission_id,
        task_id=TaskId(uid(51)),
        provider_id=offer_value.provider_id,
        offer_id=offer_value.id,
        attempt_id=AttemptId(uid(52)),
        evidence_class=EvidenceClass.MEASURED_TRIAL,
        quality=BasisPoints(9_200),
        latency_ms=123,
        cost=Money(5, "USD"),
        raw_samples=("sample",),
    )
    row = audition_converter.from_domain(source)
    assert audition_converter.to_domain(row) == source
    row["attempt_id"] = None
    assert audition_converter.to_domain(row).attempt_id is None
