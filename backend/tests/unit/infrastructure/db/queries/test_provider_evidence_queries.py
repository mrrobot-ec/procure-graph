"""SQL provider evidence adapter maps candidate rows without deciding reuse policy."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from procuregraph.application.ports.provider_evidence_queries import (
    ProviderEvidenceProfile,
    ReusableEvidenceQuery,
)
from procuregraph.domain.shared.ids import MissionId, ProviderId
from procuregraph.infrastructure.db.queries.provider_evidence_queries import (
    SqlProviderEvidenceQueries,
)

from .conftest import FakeSession, FakeSessions

NOW = datetime(2026, 8, 8, 12, tzinfo=UTC)


def query(
    *providers: str,
    source_mission_id: MissionId | None = None,
    audition_ids: tuple[UUID, ...] = (),
) -> ReusableEvidenceQuery:
    return ReusableEvidenceQuery(
        target_mission_id=MissionId(uuid4()),
        profile=ProviderEvidenceProfile(
            objective="process_support_ticket_batch",
            quantity=1000,
            deadline_seconds=300,
            provider_ids=tuple(ProviderId(provider) for provider in providers),
        ),
        as_of=NOW,
        source_mission_id=source_mission_id,
        audition_ids=audition_ids,
    )


def row(
    source_mission_id: object,
    provider_id: str,
    audition_id: object,
    event_seq: int | None,
    *,
    verification_seq: int | None = 40,
) -> dict[str, object]:
    return {
        "audition_id": audition_id,
        "source_mission_id": source_mission_id,
        "source_task_id": uuid4(),
        "provider_id": provider_id,
        "evidence_class": "provider_claim",
        "quality_bp": 9700,
        "latency_ms": 900,
        "cost_minor": 5,
        "observed_at": NOW,
        "source_status": "failed",
        "source_objective": "process_support_ticket_batch",
        "source_quantity": "1000",
        "source_deadline_seconds": 300,
        "source_provider_ids": ["provider-a", "provider-b"],
        "source_event_seq": event_seq,
        "source_event_occurred_at": NOW if event_seq is not None else None,
        "source_event_payload": {"provider_id": provider_id} if event_seq is not None else None,
        "verification_event_seq": verification_seq,
        "verification_occurred_at": NOW if verification_seq is not None else None,
    }


async def test_empty_provider_profile_fails_closed_without_querying() -> None:
    session = FakeSession()
    adapter = SqlProviderEvidenceQueries(FakeSessions(session))
    assert await adapter.candidates(query()) == ()
    assert session.statements == []


async def test_candidate_rows_preserve_untrusted_status_class_and_raw_proofs() -> None:
    source = uuid4()
    audition_a = uuid4()
    audition_b = uuid4()
    repeated = row(source, "provider-a", audition_a, 12, verification_seq=41)
    session = FakeSession(
        results=[
            [
                row(source, "provider-a", audition_a, 12),
                repeated,
                row(source, "provider-b", audition_b, None),
            ]
        ]
    )
    adapter = SqlProviderEvidenceQueries(FakeSessions(session))

    (candidate_set,) = await adapter.candidates(query("provider-a", "provider-b"))

    assert candidate_set.source_mission_id == MissionId(source)
    assert candidate_set.source_status == "failed"
    assert [item.seq for item in candidate_set.verifications] == [40, 41]
    assert len(candidate_set.auditions) == 2
    assert candidate_set.auditions[0].evidence_class.value == "provider_claim"
    assert candidate_set.auditions[0].event_proof is not None
    assert candidate_set.auditions[1].event_proof is None


async def test_sql_only_scopes_candidates_and_does_not_encode_reuse_business_policy() -> None:
    source = MissionId(uuid4())
    audition_id = uuid4()
    session = FakeSession(results=[[]])
    adapter = SqlProviderEvidenceQueries(FakeSessions(session))

    assert (
        await adapter.candidates(
            query(
                "provider-a",
                source_mission_id=source,
                audition_ids=(audition_id,),
            )
        )
        == ()
    )

    statement = str(session.statements[0])
    assert "auditions.mission_id" in statement
    assert "auditions.id IN" in statement
    assert "source_mandates.status" not in statement.split("WHERE", 1)[-1]
    assert "auditions.evidence_class IN" not in statement
    assert "auditions.created_at >" not in statement
