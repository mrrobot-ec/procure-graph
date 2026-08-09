"""Crash recovery invariants that require real PostgreSQL transactions."""

from __future__ import annotations

import json
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from procuregraph.application.ports.mission_idempotency import MissionClaimDisposition
from procuregraph.domain.shared.ids import MissionId
from procuregraph.infrastructure.db.advisory_locks import PostgresMissionLocks
from procuregraph.infrastructure.db.attack_simulation import SqlAttackSimulationSwitch
from procuregraph.infrastructure.db.mission_idempotency import SqlMissionIdempotency
from procuregraph.infrastructure.db.queries.mission_queries import SqlMissionQueries
from procuregraph.infrastructure.graph.api_adapters import _run_admission_key


async def test_mission_commit_atomically_finalizes_its_idempotency_response(
    engine: AsyncEngine,
) -> None:
    """A crash after COMMIT but before the handler resumes cannot orphan success."""
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    owner = uuid4()
    retry_owner = uuid4()
    key = f"atomic-mission-{uuid4()}"
    request_hash = "a" * 64
    store = SqlMissionIdempotency(sessions, owner_factory=lambda: owner)

    claim = await store.claim(key, request_hash)
    assert claim.disposition is MissionClaimDisposition.CLAIMED
    assert claim.owner == owner

    compiled = {
        "objective": "atomic mission",
        "minimum_quality_bp": 9500,
    }
    async with sessions() as session, session.begin():
        await session.execute(
            text(
                "INSERT INTO mandates "
                "(id, status, raw_prompt, compiled, quality_target_bp, "
                " deadline_seconds, budget_minor, currency) "
                "VALUES (:id, 'active', 'atomic mission', CAST(:compiled AS jsonb), "
                "9500, 300, 2000, 'USD')"
            ),
            {"id": owner, "compiled": json.dumps(compiled)},
        )
        # The trigger ran in this very transaction, not in a later finalizer.
        status = (
            await session.execute(
                text(
                    "SELECT status FROM idempotency_keys "
                    "WHERE scope = 'create_mission' AND key = :key"
                ),
                {"key": key},
            )
        ).scalar_one()
        assert status == "completed"

    # Simulate the process dying before SqlMissionIdempotency.complete().  A
    # fresh process replays the committed response instead of creating a second
    # mission or seeing a stuck in-progress claim.
    replay_store = SqlMissionIdempotency(sessions, owner_factory=lambda: retry_owner)
    replay = await replay_store.claim(key, request_hash)
    assert replay.disposition is MissionClaimDisposition.COMPLETED
    assert replay.response is not None
    assert replay.response.id == MissionId(owner)


async def test_expired_claim_lease_is_reclaimed_by_a_new_owner(engine: AsyncEngine) -> None:
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    incumbent = uuid4()
    successor = uuid4()
    key = f"expired-mission-{uuid4()}"
    request_hash = "b" * 64
    async with sessions() as session, session.begin():
        await session.execute(
            text(
                "INSERT INTO idempotency_keys "
                "(scope, key, request_hash, status, owner, lease_expires_at) "
                "VALUES ('create_mission', :key, :request_hash, 'in_progress', "
                ":owner, now() - interval '1 second')"
            ),
            {"key": key, "request_hash": request_hash, "owner": incumbent},
        )

    claim = await SqlMissionIdempotency(sessions, owner_factory=lambda: successor).claim(
        key, request_hash
    )

    assert claim.disposition is MissionClaimDisposition.CLAIMED
    assert claim.owner == successor


async def test_attack_simulation_survives_adapter_recreation_and_matches_reads(
    engine: AsyncEngine,
) -> None:
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    mission_id = uuid4()
    async with sessions() as session, session.begin():
        await session.execute(
            text(
                "INSERT INTO mandates "
                "(id, status, raw_prompt, compiled, quality_target_bp, "
                " deadline_seconds, budget_minor, currency) "
                "VALUES (:id, 'active', 'durable attack', "
                "CAST(:compiled AS jsonb), "
                "9500, 300, 2000, 'USD')"
            ),
            {
                "id": mission_id,
                "compiled": json.dumps({"objective": "durable attack", "minimum_quality_bp": 9500}),
            },
        )

    await SqlAttackSimulationSwitch(sessions).set(MissionId(mission_id), True)

    restarted = SqlAttackSimulationSwitch(sessions)
    read_model = await SqlMissionQueries(sessions).get(MissionId(mission_id))
    assert await restarted.enabled_for(MissionId(mission_id)) is True
    assert read_model is not None
    assert read_model.attack_simulation_enabled is True


async def test_two_api_workers_compete_for_durable_run_admission(engine: AsyncEngine) -> None:
    locks = PostgresMissionLocks(engine)
    key = _run_admission_key(str(uuid4()))
    winner = locks.hold(key)
    loser = locks.hold(key)

    assert await winner.__aenter__() is True
    try:
        assert await loser.__aenter__() is False
        await loser.__aexit__(None, None, None)
    finally:
        await winner.__aexit__(None, None, None)

    successor = locks.hold(key)
    assert await successor.__aenter__() is True
    await successor.__aexit__(None, None, None)
