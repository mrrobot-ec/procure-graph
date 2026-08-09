"""Grant reservation totals cannot exceed their spend-grant envelope."""

import asyncio
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from .seeding import seed_agent_with_prompt, seed_mission, seed_proposal


async def _seed_grant(conn: AsyncConnection, maximum: int | None) -> str:
    agent_id, _ = await seed_agent_with_prompt(conn)
    grant_id = str(uuid4())
    await conn.execute(
        text(
            "INSERT INTO spend_grants"
            " (id, agent_id, max_per_task_minor, max_total_minor, granted_by)"
            " VALUES (:id, :agent, 10000, :maximum, 'ops@example.test')"
        ),
        {"id": grant_id, "agent": agent_id, "maximum": maximum},
    )
    return grant_id


async def _reserve(
    conn: AsyncConnection, grant_id: str, proposal_id: str, amount: int, status: str
) -> None:
    await conn.execute(
        text(
            "INSERT INTO grant_reservations"
            " (id, grant_id, proposal_id, amount_minor, status)"
            " VALUES (:id, :grant, :proposal, :amount, :status)"
        ),
        {
            "id": str(uuid4()),
            "grant": grant_id,
            "proposal": proposal_id,
            "amount": amount,
            "status": status,
        },
    )


@pytest.mark.parametrize("first_status", ["reserved", "committed"])
async def test_reserved_and_committed_sum_cannot_exceed_grant_envelope(
    conn: AsyncConnection, first_status: str
) -> None:
    grant_id = await _seed_grant(conn, 1_000)
    first = await seed_proposal(conn, await seed_mission(conn))
    second = await seed_proposal(conn, await seed_mission(conn))
    await _reserve(conn, grant_id, first.proposal_id, 600, first_status)
    await conn.commit()

    await _reserve(conn, grant_id, second.proposal_id, 401, "reserved")
    with pytest.raises(DBAPIError, match="grant envelope exceeded"):
        await conn.commit()


async def test_released_and_uncapped_reservations_do_not_exceed_an_envelope(
    conn: AsyncConnection,
) -> None:
    released_grant = await _seed_grant(conn, 1_000)
    uncapped_grant = await _seed_grant(conn, None)
    released = await seed_proposal(conn, await seed_mission(conn))
    uncapped = await seed_proposal(conn, await seed_mission(conn))
    await _reserve(conn, released_grant, released.proposal_id, 50_000, "released")
    await _reserve(conn, uncapped_grant, uncapped.proposal_id, 50_000, "reserved")
    await conn.commit()


async def test_grant_limit_cannot_be_lowered_below_existing_consumption(
    conn: AsyncConnection,
) -> None:
    grant_id = await _seed_grant(conn, 1_000)
    proposal = await seed_proposal(conn, await seed_mission(conn))
    await _reserve(conn, grant_id, proposal.proposal_id, 600, "reserved")
    await conn.commit()
    await conn.execute(
        text("UPDATE spend_grants SET max_total_minor = 599 WHERE id = :grant"),
        {"grant": grant_id},
    )
    with pytest.raises(DBAPIError, match="grant envelope exceeded"):
        await conn.commit()


async def test_concurrent_reservations_cannot_overrun_grant_envelope(
    conn: AsyncConnection, engine: AsyncEngine
) -> None:
    grant_id = await _seed_grant(conn, 1_000)
    first = await seed_proposal(conn, await seed_mission(conn))
    second = await seed_proposal(conn, await seed_mission(conn))
    await conn.commit()

    async def reserve_and_commit(proposal_id: str) -> bool:
        async with engine.connect() as worker:
            await _reserve(worker, grant_id, proposal_id, 600, "reserved")
            try:
                await worker.commit()
            except DBAPIError:
                await worker.rollback()
                return False
            return True

    outcomes = await asyncio.gather(
        reserve_and_commit(first.proposal_id), reserve_and_commit(second.proposal_id)
    )
    assert sorted(outcomes) == [False, True]
