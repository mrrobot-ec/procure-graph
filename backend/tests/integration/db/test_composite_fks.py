"""Same-mission integrity: composite FKs stop cross-mission references cold."""

from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from .seeding import seed_mission, seed_proposal


async def test_proposal_cannot_reference_sibling_mission_pool(
    conn: AsyncConnection,
) -> None:
    mission_a = await seed_mission(conn)
    mission_b = await seed_mission(conn)
    proposal_a = await seed_proposal(conn, mission_a)
    await conn.commit()
    with pytest.raises(IntegrityError, match="violates foreign key"):
        await conn.execute(
            text(
                "INSERT INTO payment_proposals"
                " (id, mission_id, pool_id, task_id, provider_id, rail, amount_minor, state)"
                " VALUES (:id, :m, :pool, :task, :prov, 'rain_card', 100, 'proposed')"
            ),
            {
                "id": str(uuid4()),
                "m": mission_a.mission_id,
                "pool": mission_b.pool_id,  # sibling mission's pool
                "task": proposal_a.task_id,
                "prov": proposal_a.provider_id,
            },
        )
    await conn.rollback()


async def test_attempt_cannot_reference_sibling_mission_proposal(
    conn: AsyncConnection,
) -> None:
    mission_a = await seed_mission(conn)
    mission_b = await seed_mission(conn)
    proposal_a = await seed_proposal(conn, mission_a)
    await conn.commit()
    with pytest.raises(IntegrityError, match="violates foreign key"):
        await conn.execute(
            text(
                "INSERT INTO payment_attempts"
                " (id, proposal_id, mission_id, idempotency_key, status, request_digest)"
                " VALUES (:id, :p, :m, :key, 'pending', 'digest')"
            ),
            {
                "id": str(uuid4()),
                "p": proposal_a.proposal_id,
                "m": mission_b.mission_id,  # proposal belongs to mission A
                "key": f"att-{uuid4()}",
            },
        )
    await conn.rollback()


async def test_proposal_cannot_reference_sibling_mission_task(
    conn: AsyncConnection,
) -> None:
    mission_a = await seed_mission(conn)
    mission_b = await seed_mission(conn)
    proposal_a = await seed_proposal(conn, mission_a)
    proposal_b = await seed_proposal(conn, mission_b)
    await conn.commit()
    with pytest.raises(IntegrityError, match="payment_proposals_task_id_mission_id_fkey"):
        await conn.execute(
            text(
                "INSERT INTO payment_proposals"
                " (id, mission_id, pool_id, task_id, provider_id, rail, amount_minor, state)"
                " VALUES (:id, :mission, :pool, :task, :provider, 'rain_card', 100, 'proposed')"
            ),
            {
                "id": str(uuid4()),
                "mission": mission_a.mission_id,
                "pool": mission_a.pool_id,
                "task": proposal_b.task_id,
                "provider": proposal_a.provider_id,
            },
        )
    await conn.rollback()


async def test_proposal_may_explicitly_have_no_task_link(conn: AsyncConnection) -> None:
    mission = await seed_mission(conn)
    seeded = await seed_proposal(conn, mission)

    await conn.execute(
        text(
            "INSERT INTO payment_proposals"
            " (id, mission_id, pool_id, task_id, provider_id, rail, amount_minor, state)"
            " VALUES (:id, :mission, :pool, NULL, :provider, 'rain_card', 500, 'proposed')"
        ),
        {
            "id": str(uuid4()),
            "mission": mission.mission_id,
            "pool": mission.pool_id,
            "provider": seeded.provider_id,
        },
    )
    await conn.commit()


async def _insert_attempt(conn: AsyncConnection, proposal_id: str, mission_id: str) -> str:
    attempt_id = str(uuid4())
    await conn.execute(
        text(
            "INSERT INTO payment_attempts"
            " (id, proposal_id, mission_id, idempotency_key, status, request_digest)"
            " VALUES (:id, :proposal, :mission, :key, 'pending', 'digest')"
        ),
        {
            "id": attempt_id,
            "proposal": proposal_id,
            "mission": mission_id,
            "key": f"attempt-{uuid4()}",
        },
    )
    return attempt_id


async def _insert_offer(conn: AsyncConnection, mission_id: str, provider_id: str) -> str:
    offer_id = str(uuid4())
    await conn.execute(
        text(
            "INSERT INTO provider_offers"
            " (id, mission_id, provider_id, price_minor, pricing_model,"
            " merchant_id, merchant_name)"
            " VALUES (:id, :mission, :provider, 100, 'flat_bundle', 'merchant', 'Merchant')"
        ),
        {"id": offer_id, "mission": mission_id, "provider": provider_id},
    )
    return offer_id


@pytest.mark.parametrize("foreign_reference", ["task", "offer", "attempt"])
async def test_audition_composite_references_must_share_its_mission(
    conn: AsyncConnection, foreign_reference: str
) -> None:
    mission_a = await seed_mission(conn)
    mission_b = await seed_mission(conn)
    proposal_a = await seed_proposal(conn, mission_a)
    proposal_b = await seed_proposal(conn, mission_b)
    offer_a = await _insert_offer(conn, mission_a.mission_id, proposal_a.provider_id)
    offer_b = await _insert_offer(conn, mission_b.mission_id, proposal_b.provider_id)
    attempt_a = await _insert_attempt(conn, proposal_a.proposal_id, mission_a.mission_id)
    attempt_b = await _insert_attempt(conn, proposal_b.proposal_id, mission_b.mission_id)
    await conn.commit()

    values = {
        "task": proposal_a.task_id,
        "offer": offer_a,
        "attempt": attempt_a,
    }
    values[foreign_reference] = {
        "task": proposal_b.task_id,
        "offer": offer_b,
        "attempt": attempt_b,
    }[foreign_reference]
    constraint = (
        "auditions_attempt_fk"
        if foreign_reference == "attempt"
        else rf"auditions_{foreign_reference}_id_mission_id_fkey"
    )
    with pytest.raises(IntegrityError, match=constraint):
        await conn.execute(
            text(
                "INSERT INTO auditions"
                " (id, mission_id, task_id, provider_id, offer_id, attempt_id,"
                " evidence_class, quality_bp, latency_ms, cost_minor)"
                " VALUES (:id, :mission, :task, :provider, :offer, :attempt,"
                " 'measured_production', 9000, 50, 100)"
            ),
            {
                "id": str(uuid4()),
                "mission": mission_a.mission_id,
                "provider": proposal_a.provider_id,
                **values,
            },
        )
    await conn.rollback()


@pytest.mark.parametrize("foreign_reference", ["task", "attempt"])
async def test_outcome_verification_composite_references_share_its_mission(
    conn: AsyncConnection, foreign_reference: str
) -> None:
    mission_a = await seed_mission(conn)
    mission_b = await seed_mission(conn)
    proposal_a = await seed_proposal(conn, mission_a)
    proposal_b = await seed_proposal(conn, mission_b)
    attempt_a = await _insert_attempt(conn, proposal_a.proposal_id, mission_a.mission_id)
    attempt_b = await _insert_attempt(conn, proposal_b.proposal_id, mission_b.mission_id)
    await conn.commit()

    values = {"task": proposal_a.task_id, "attempt": attempt_a}
    values[foreign_reference] = {
        "task": proposal_b.task_id,
        "attempt": attempt_b,
    }[foreign_reference]
    with pytest.raises(IntegrityError, match=r"outcome_verifications_.*_mission_id_fkey"):
        await conn.execute(
            text(
                "INSERT INTO outcome_verifications"
                " (id, mission_id, task_id, attempt_id, quality_bp, elapsed_ms, verdict)"
                " VALUES (:id, :mission, :task, :attempt, 9000, 50, 'pass')"
            ),
            {"id": str(uuid4()), "mission": mission_a.mission_id, **values},
        )
    await conn.rollback()
