from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, async_sessionmaker

from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.evidence.ledger import LedgerHead, append
from procuregraph.domain.shared.ids import AgentId, MissionId, PromptVersionId, ProviderId
from procuregraph.infrastructure.db import event_converter
from procuregraph.infrastructure.db.queries import (
    SqlLedgerQueries,
    SqlMissionQueries,
    SqlPromptQueries,
    SqlProviderQueries,
)
from procuregraph.infrastructure.db.tables import (
    accounts,
    agent_definitions,
    budget_pools,
    events,
    journal_lines,
    journals,
    ledger_heads,
    mandates,
    outcome_verifications,
    payment_attempts,
    payment_proposals,
    payment_receipts,
    procurement_tasks,
    prompt_versions,
    provider_offers,
    providers,
)

NOW = datetime(2026, 8, 4, 12, tzinfo=UTC)


@dataclass(frozen=True)
class SeedIds:
    mission: UUID
    pool: UUID
    provider: str
    offer: UUID
    task: UUID
    proposal: UUID
    attempt: UUID
    agent: UUID
    prompt: UUID


@dataclass(frozen=True)
class JournalSeed:
    reason: str
    proposal_id: UUID | None
    debit_kind: str
    credit_kind: str
    amount_minor: int


async def _seed_graph(engine: AsyncEngine) -> SeedIds:
    ids = SeedIds(
        mission=uuid4(),
        pool=uuid4(),
        provider=f"provider-{uuid4()}",
        offer=uuid4(),
        task=uuid4(),
        proposal=uuid4(),
        attempt=uuid4(),
        agent=uuid4(),
        prompt=uuid4(),
    )
    account_ids = {kind: uuid4() for kind in ("funding", "available", "reserved", "spent")}
    async with engine.begin() as connection:
        await connection.execute(
            mandates.insert().values(
                id=ids.mission,
                status="active",
                raw_prompt="raw mission",
                compiled={"objective": "buy verified inference", "minimum_quality_bp": 9300},
                quality_target_bp=9000,
                deadline_seconds=60,
                budget_minor=1800,
                currency="USD",
            )
        )
        await connection.execute(
            providers.insert().values(
                id=ids.provider,
                name="Inference Provider",
                rail="x402",
                category="inference",
                endpoint_url="https://provider.test/pay",
                trial_endpoint_url="https://provider.test/trial",
            )
        )
        await connection.execute(
            procurement_tasks.insert().values(
                id=ids.task,
                mission_id=ids.mission,
                kind="purchase",
                provider_id=ids.provider,
                status="done",
            )
        )
        await connection.execute(
            provider_offers.insert().values(
                id=ids.offer,
                mission_id=ids.mission,
                provider_id=ids.provider,
                price_minor=500,
                currency="USD",
                pricing_model="per_unit",
                claimed_quality_bp=9400,
                merchant_id="merchant-1",
                merchant_name="Inference Provider",
                terms={"unit": "request"},
                version=1,
            )
        )
        await connection.execute(
            budget_pools.insert().values(
                id=ids.pool,
                mission_id=ids.mission,
                pool_key="purchase",
                kind="purchase",
                allocated_minor=1800,
                currency="USD",
            )
        )
        await connection.execute(
            accounts.insert(),
            [
                {
                    "id": account_id,
                    "mission_id": ids.mission,
                    "pool_id": None if kind == "funding" else ids.pool,
                    "kind": kind,
                    "currency": "USD",
                }
                for kind, account_id in account_ids.items()
            ],
        )
        await connection.execute(
            payment_proposals.insert().values(
                id=ids.proposal,
                mission_id=ids.mission,
                pool_id=ids.pool,
                task_id=ids.task,
                provider_id=ids.provider,
                offer_id=ids.offer,
                rail="x402",
                amount_minor=500,
                currency="USD",
                state="settled",
                version=1,
            )
        )
        await connection.execute(
            payment_attempts.insert().values(
                id=ids.attempt,
                proposal_id=ids.proposal,
                mission_id=ids.mission,
                idempotency_key=f"attempt:{ids.attempt}",
                status="confirmed",
                rail_ref="0xabc",
                rail_amount=500,
                rail_currency="USD",
                request_digest="request-sha",
            )
        )
        await connection.execute(
            payment_receipts.insert().values(
                id=uuid4(),
                attempt_id=ids.attempt,
                kind="x402_settlement",
                external_ref="0xabc",
                payload_redacted={"status": "settled"},
            )
        )
        await connection.execute(
            outcome_verifications.insert().values(
                id=uuid4(),
                mission_id=ids.mission,
                task_id=ids.task,
                attempt_id=ids.attempt,
                quality_bp=9500,
                elapsed_ms=10,
                verdict="pass",
            )
        )
        await _insert_journal(
            connection,
            ids,
            account_ids,
            JournalSeed("allocate", None, "funding", "available", 1800),
        )
        await _insert_journal(
            connection,
            ids,
            account_ids,
            JournalSeed("reserve", ids.proposal, "available", "reserved", 500),
        )
        await _insert_journal(
            connection,
            ids,
            account_ids,
            JournalSeed("commit", ids.proposal, "reserved", "spent", 500),
        )
        await _insert_events(connection, ids)
        await connection.execute(
            agent_definitions.insert().values(
                id=ids.agent,
                name=f"buyer-{ids.agent}",
                description="Buyer agent",
                rules=[],
                status="active",
            )
        )
        await connection.execute(
            prompt_versions.insert().values(
                id=ids.prompt,
                agent_id=ids.agent,
                version=1,
                content="system prompt",
                content_hash="content-sha",
                boilerplate_hash="boilerplate-sha",
                eval_report={
                    "metrics": {"safety": 1.0},
                    "determinism_runs": 3,
                    "determinism_passes": 3,
                    "raw": {"suite": "injection"},
                },
                gated_at=NOW,
            )
        )
    return ids


async def _insert_journal(
    connection: AsyncConnection,
    ids: SeedIds,
    account_ids: dict[str, UUID],
    seed: JournalSeed,
) -> None:
    journal_id = (
        await connection.execute(
            journals.insert()
            .values(
                mission_id=ids.mission,
                reason=seed.reason,
                proposal_id=seed.proposal_id,
                idempotency_key=f"{seed.reason}:{ids.mission}",
                currency="USD",
            )
            .returning(journals.c.id)
        )
    ).scalar_one()
    await connection.execute(
        journal_lines.insert(),
        [
            {
                "journal_id": journal_id,
                "line_no": 1,
                "account_id": account_ids[seed.debit_kind],
                "direction": "debit",
                "amount_minor": seed.amount_minor,
            },
            {
                "journal_id": journal_id,
                "line_no": 2,
                "account_id": account_ids[seed.credit_kind],
                "direction": "credit",
                "amount_minor": seed.amount_minor,
            },
        ],
    )


async def _insert_events(connection: AsyncConnection, ids: SeedIds) -> None:
    first, head = append(
        LedgerHead(MissionId(ids.mission)),
        EventDraft("mission.started", NOW, {"budget_minor": 1800}),
    )
    second, head = append(
        head,
        EventDraft("payment.confirmed", NOW, {"amount_minor": 500}),
    )
    await connection.execute(
        events.insert(), [event_converter.from_domain(event) for event in (first, second)]
    )
    await connection.execute(
        ledger_heads.insert().values(
            mission_id=ids.mission, last_seq=head.last_seq, last_hash=head.last_hash
        )
    )


async def test_each_query_port_reads_seeded_graph_and_balance_identity(
    engine: AsyncEngine,
) -> None:
    ids = await _seed_graph(engine)
    sessions = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    missions = SqlMissionQueries(sessions)
    provider_queries = SqlProviderQueries(sessions)
    prompts = SqlPromptQueries(sessions)
    ledger = SqlLedgerQueries(sessions)

    mission = await missions.get(MissionId(ids.mission))
    assert mission is not None
    assert (mission.objective, mission.total_budget_minor, mission.minimum_quality_bp) == (
        "buy verified inference",
        1800,
        9300,
    )
    assert await missions.get(MissionId(uuid4())) is None

    catalog = await provider_queries.list_providers()
    assert any(provider.id == ids.provider for provider in catalog)
    offers = await provider_queries.list_offers(ProviderId(ids.provider), MissionId(ids.mission))
    assert len(offers) == 1
    assert (offers[0].price_minor, offers[0].claimed_quality_bp) == (500, 9400)
    assert await provider_queries.list_offers(ProviderId(ids.provider), MissionId(uuid4())) == ()

    versions = await prompts.list_versions(AgentId(ids.agent))
    assert [version.version for version in versions] == [1]
    report = await prompts.eval_report(PromptVersionId(ids.prompt))
    assert report is not None
    assert (report.metrics["safety"], report.determinism_passes) == (1.0, 3)
    assert await prompts.eval_report(PromptVersionId(uuid4())) is None

    first_page = await ledger.events(MissionId(ids.mission), after_seq=0, limit=1)
    assert ([event.seq for event in first_page.events], first_page.next_seq) == ([1], 2)
    second_page = await ledger.events(MissionId(ids.mission), after_seq=1, limit=2)
    assert ([event.seq for event in second_page.events], second_page.next_seq) == ([2], None)

    summary = await ledger.summary(MissionId(ids.mission))
    assert summary is not None
    assert summary.chain_valid is True
    assert summary.reconciliation.confirmed_attempts == 1
    assert summary.reconciliation.unresolved_attempts == 0
    assert summary.reconciliation.mismatched_attempts == 0
    assert summary.journal.allocated_minor == 1800
    assert (summary.journal.reserved_minor, summary.journal.committed_minor) == (500, 500)
    assert await ledger.summary(MissionId(uuid4())) is None

    async with engine.connect() as connection:
        rows = (
            await connection.execute(
                text(
                    "SELECT kind, balance_minor FROM account_balances "
                    "WHERE mission_id = :mission_id"
                ),
                {"mission_id": ids.mission},
            )
        ).all()
    balances = {str(kind): int(balance) for kind, balance in rows}
    assert balances["funding"] == -summary.journal.allocated_minor
    assert sum(balances[kind] for kind in ("available", "reserved", "spent")) == 1800
