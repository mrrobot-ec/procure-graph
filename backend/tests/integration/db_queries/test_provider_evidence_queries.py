from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, async_sessionmaker

from procuregraph.application.ports.provider_evidence_queries import (
    ProviderEvidenceProfile,
    ReusableEvidenceQuery,
)
from procuregraph.application.procurement.evidence_reuse_policy import EvidenceReusePolicy
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.evidence.ledger import LedgerHead, append
from procuregraph.domain.shared.ids import MissionId, ProviderId, TaskId
from procuregraph.infrastructure.db import event_converter
from procuregraph.infrastructure.db.queries.provider_evidence_queries import (
    SqlProviderEvidenceQueries,
)
from procuregraph.infrastructure.db.tables import (
    auditions,
    events,
    ledger_heads,
    mandates,
    procurement_tasks,
    provider_offers,
    providers,
)

NOW = datetime(2026, 8, 8, 12, tzinfo=UTC)


async def test_only_recent_trusted_ledgered_evidence_is_reusable(engine: AsyncEngine) -> None:
    provider_id = ProviderId(f"provider-{uuid4()}")
    poison_source = MissionId(uuid4())
    trusted_source = MissionId(uuid4())
    target = MissionId(uuid4())
    poison_audition = await _seed_episode(engine, poison_source, provider_id, "provider_claim")
    trusted_audition = await _seed_episode(
        engine, trusted_source, provider_id, "measured_production"
    )
    await _seed_target(engine, target, provider_id)
    queries = SqlProviderEvidenceQueries(
        async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    )
    profile = ProviderEvidenceProfile(
        objective="process_support_ticket_batch",
        quantity=1000,
        deadline_seconds=300,
        provider_ids=(provider_id,),
    )

    policy = EvidenceReusePolicy()
    poison_query = ReusableEvidenceQuery(
        target_mission_id=target,
        profile=profile,
        as_of=NOW,
        source_mission_id=poison_source,
        audition_ids=(poison_audition,),
    )
    trusted_query = ReusableEvidenceQuery(target_mission_id=target, profile=profile, as_of=NOW)
    stale_query = ReusableEvidenceQuery(
        target_mission_id=target,
        profile=profile,
        as_of=NOW + timedelta(hours=25),
    )
    poison = policy.select(poison_query, await queries.candidates(poison_query))
    trusted = policy.select(trusted_query, await queries.candidates(trusted_query))
    stale = policy.select(stale_query, await queries.candidates(stale_query))

    assert poison is None
    assert trusted is not None
    assert trusted.source_mission_id == trusted_source
    assert trusted.verification_event_seq == 3
    assert trusted.auditions[0].audition_id == trusted_audition
    assert trusted.auditions[0].source_event_seq == 2
    assert stale is None


async def _seed_episode(
    engine: AsyncEngine,
    mission_id: MissionId,
    provider_id: ProviderId,
    evidence_class: str,
) -> UUID:
    offer_id = uuid4()
    task_id = uuid4()
    audition_id = uuid4()
    async with engine.begin() as connection:
        await _insert_provider(connection, provider_id)
        await connection.execute(
            mandates.insert().values(
                id=mission_id,
                status="completed",
                raw_prompt="profile",
                compiled={"objective": "process_support_ticket_batch", "quantity": 1000},
                quality_target_bp=9500,
                deadline_seconds=300,
                budget_minor=2000,
                currency="USD",
                created_at=NOW - timedelta(hours=2),
            )
        )
        await connection.execute(
            provider_offers.insert().values(
                id=offer_id,
                mission_id=mission_id,
                provider_id=provider_id,
                price_minor=1200,
                currency="USD",
                pricing_model="flat_bundle",
                merchant_id=str(provider_id),
                merchant_name="Provider",
                version=1,
                created_at=NOW - timedelta(hours=2),
            )
        )
        await connection.execute(
            procurement_tasks.insert().values(
                id=task_id,
                mission_id=mission_id,
                kind="audition",
                provider_id=provider_id,
                status="done",
                created_at=NOW - timedelta(hours=1),
            )
        )
        await connection.execute(
            auditions.insert().values(
                id=audition_id,
                mission_id=mission_id,
                task_id=task_id,
                provider_id=provider_id,
                offer_id=offer_id,
                evidence_class=evidence_class,
                quality_bp=9700,
                latency_ms=900,
                cost_minor=5,
                raw_samples=[],
                created_at=NOW - timedelta(hours=1),
            )
        )
        await _insert_episode_events(connection, mission_id, task_id, provider_id, evidence_class)
    return audition_id


async def _seed_target(engine: AsyncEngine, mission_id: MissionId, provider_id: ProviderId) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            mandates.insert().values(
                id=mission_id,
                status="active",
                raw_prompt="profile",
                compiled={"objective": "process_support_ticket_batch", "quantity": 1000},
                quality_target_bp=9500,
                deadline_seconds=300,
                budget_minor=2000,
                currency="USD",
                created_at=NOW,
            )
        )
        await connection.execute(
            provider_offers.insert().values(
                id=uuid4(),
                mission_id=mission_id,
                provider_id=provider_id,
                price_minor=1200,
                currency="USD",
                pricing_model="flat_bundle",
                merchant_id=str(provider_id),
                merchant_name="Provider",
                version=1,
                created_at=NOW,
            )
        )


async def _insert_provider(connection: AsyncConnection, provider_id: ProviderId) -> None:
    await connection.execute(
        pg_insert(providers)
        .values(
            id=provider_id,
            name="Provider",
            rail="x402",
            category="ai_services",
            endpoint_url="https://provider.test",
        )
        .on_conflict_do_nothing(index_elements=[providers.c.id])
    )


async def _insert_episode_events(
    connection: AsyncConnection,
    mission_id: MissionId,
    task_id: UUID,
    provider_id: ProviderId,
    evidence_class: str,
) -> None:
    head = LedgerHead(mission_id)
    drafts = (
        EventDraft("mission.created", NOW - timedelta(hours=2), {"objective": "profile"}),
        EventDraft(
            "audition.completed",
            NOW - timedelta(hours=1),
            {
                "provider_id": str(provider_id),
                "evidence_class": evidence_class,
                "quality_bp": 9700,
                "latency_ms": 900,
                "cost_minor": 5,
            },
            task_id=TaskId(task_id),
        ),
        EventDraft(
            "verification.completed",
            NOW - timedelta(minutes=30),
            {"state": "verified"},
        ),
    )
    for draft in drafts:
        event, head = append(head, draft)
        await connection.execute(events.insert().values(**event_converter.from_domain(event)))
    await connection.execute(
        ledger_heads.insert().values(
            mission_id=mission_id,
            last_seq=head.last_seq,
            last_hash=head.last_hash,
        )
    )
