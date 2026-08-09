"""Declared and journalized budget invariants from design/02 §5-§6."""

from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection

from .seeding import allocate_pool, post_journal, seed_mission, seed_proposal


async def test_declared_pool_allocations_cannot_exceed_mandate_budget(
    conn: AsyncConnection,
) -> None:
    mission = await seed_mission(conn, budget_minor=10_000)
    await conn.execute(
        text(
            "INSERT INTO budget_pools"
            " (id, mission_id, pool_key, kind, allocated_minor)"
            " VALUES (:id, :mission, 'extra', 'contingency', 1)"
        ),
        {"id": str(uuid4()), "mission": mission.mission_id},
    )
    with pytest.raises(DBAPIError, match="declared pool allocations 10001 exceed mandate budget"):
        await conn.commit()


async def test_budget_pool_depth_and_cycles_are_rejected(
    conn: AsyncConnection,
) -> None:
    mission = await seed_mission(conn)
    child_id = str(uuid4())
    grandchild_id = str(uuid4())
    insert = text(
        "INSERT INTO budget_pools"
        " (id, mission_id, pool_key, kind, parent_id, allocated_minor)"
        " VALUES (:id, :mission, :key, 'contingency', :parent, 0)"
    )
    await conn.execute(
        insert,
        {
            "id": child_id,
            "mission": mission.mission_id,
            "key": "child",
            "parent": mission.pool_id,
        },
    )
    await conn.execute(
        insert,
        {
            "id": grandchild_id,
            "mission": mission.mission_id,
            "key": "grandchild",
            "parent": child_id,
        },
    )
    await conn.commit()

    await conn.execute(
        insert,
        {
            "id": str(uuid4()),
            "mission": mission.mission_id,
            "key": "too-deep",
            "parent": grandchild_id,
        },
    )
    with pytest.raises(DBAPIError, match="depth exceeds 3"):
        await conn.commit()
    await conn.rollback()

    await conn.execute(
        text("UPDATE budget_pools SET parent_id = :parent WHERE id = :root"),
        {"parent": grandchild_id, "root": mission.pool_id},
    )
    with pytest.raises(DBAPIError, match="contains a cycle"):
        await conn.commit()


async def test_account_balance_identities_hold_across_posting_matrix(
    conn: AsyncConnection,
) -> None:
    mission = await seed_mission(conn, budget_minor=10_000)
    await allocate_pool(conn, mission, 5_000)
    proposal = await seed_proposal(conn, mission)
    await post_journal(
        conn,
        mission,
        "reserve",
        [
            (mission.available_account_id, "debit", 1_000),
            (mission.reserved_account_id, "credit", 1_000),
        ],
        proposal.proposal_id,
    )
    await post_journal(
        conn,
        mission,
        "commit",
        [
            (mission.reserved_account_id, "debit", 600),
            (mission.spent_account_id, "credit", 600),
        ],
        proposal.proposal_id,
    )
    await conn.commit()

    rows = (
        await conn.execute(
            text("SELECT kind, balance_minor FROM account_balances WHERE mission_id = :mission"),
            {"mission": mission.mission_id},
        )
    ).all()
    balances = {str(row.kind): int(row.balance_minor) for row in rows}
    pool_total = balances["available"] + balances["reserved"] + balances["spent"]
    assert pool_total == 5_000
    assert pool_total == -balances["funding"]
