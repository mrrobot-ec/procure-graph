"""assert_journal_valid rules 1-7 (design/02 §3) + posting matrix (§5).

The trigger is DEFERRABLE INITIALLY DEFERRED, so every rejection here happens
at COMMIT — each test asserts the commit raises.
"""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection

from .seeding import MissionSeed, allocate_pool, post_journal, seed_mission, seed_proposal


async def test_empty_journal_rejected_at_commit(conn: AsyncConnection) -> None:
    mission = await seed_mission(conn)
    await post_journal(conn, mission, "allocate", lines=[])
    with pytest.raises(DBAPIError, match="fewer than 2 lines"):
        await conn.commit()


async def test_unbalanced_journal_rejected(conn: AsyncConnection) -> None:
    mission = await seed_mission(conn)
    await post_journal(
        conn,
        mission,
        "allocate",
        [
            (mission.funding_account_id, "debit", 100),
            (mission.available_account_id, "credit", 90),
        ],
    )
    with pytest.raises(DBAPIError, match="unbalanced"):
        await conn.commit()


def _wrong_pair(mission: MissionSeed, reason: str, wrong_side: str) -> list[tuple[str, str, int]]:
    """A balanced posting with exactly one wrong side of the §5 pair."""
    wrong_debit_by_reason = {
        "allocate": mission.available_account_id,  # expects funding debit
        "reserve": mission.funding_account_id,  # expects available debit
        "commit": mission.available_account_id,  # expects reserved debit
        "release": mission.spent_account_id,  # expects reserved debit
        "refund": mission.reserved_account_id,  # expects spent debit
        "transfer": mission.funding_account_id,  # expects available debit
    }
    right_credit_by_reason = {
        "allocate": mission.available_account_id,
        "reserve": mission.reserved_account_id,
        "commit": mission.spent_account_id,
        "release": mission.available_account_id,
        "refund": mission.available_account_id,
        "transfer": mission.available_account_id,
    }
    right_debit_by_reason = {
        "allocate": mission.funding_account_id,
        "reserve": mission.available_account_id,
        "commit": mission.reserved_account_id,
        "release": mission.reserved_account_id,
        "refund": mission.spent_account_id,
        "transfer": mission.available_account_id,
    }
    wrong_credit_by_reason = {
        "allocate": mission.reserved_account_id,
        "reserve": mission.available_account_id,
        "commit": mission.available_account_id,
        "release": mission.spent_account_id,
        "refund": mission.reserved_account_id,
        "transfer": mission.reserved_account_id,
    }
    return [
        (
            (
                wrong_debit_by_reason[reason]
                if wrong_side == "debit"
                else right_debit_by_reason[reason]
            ),
            "debit",
            50,
        ),
        (
            (
                wrong_credit_by_reason[reason]
                if wrong_side == "credit"
                else right_credit_by_reason[reason]
            ),
            "credit",
            50,
        ),
    ]


@pytest.mark.parametrize(
    "reason", ["allocate", "reserve", "commit", "release", "refund", "transfer"]
)
@pytest.mark.parametrize("wrong_side", ["debit", "credit"])
async def test_wrong_posting_pair_rejected_per_reason_and_side(
    conn: AsyncConnection, reason: str, wrong_side: str
) -> None:
    mission = await seed_mission(conn)
    await allocate_pool(conn, mission, 5_000)  # give non-funding kinds headroom
    proposal_id = None
    if reason in ("reserve", "commit", "release", "refund"):
        proposal_id = (await seed_proposal(conn, mission)).proposal_id
    await post_journal(conn, mission, reason, _wrong_pair(mission, reason, wrong_side), proposal_id)
    with pytest.raises(DBAPIError, match="posting pair violates matrix"):
        await conn.commit()


async def test_journal_line_on_other_mission_account_rejected(
    conn: AsyncConnection,
) -> None:
    mission_a = await seed_mission(conn)
    mission_b = await seed_mission(conn)
    await post_journal(
        conn,
        mission_a,
        "allocate",
        [
            (mission_a.funding_account_id, "debit", 100),
            (mission_b.available_account_id, "credit", 100),
        ],
    )
    with pytest.raises(DBAPIError, match="outside journal mission"):
        await conn.commit()


async def test_non_funding_balance_cannot_go_negative(conn: AsyncConnection) -> None:
    mission = await seed_mission(conn)
    await allocate_pool(conn, mission, 1_000)
    proposal = await seed_proposal(conn, mission)
    await post_journal(
        conn,
        mission,
        "reserve",
        [
            (mission.available_account_id, "debit", 2_000),
            (mission.reserved_account_id, "credit", 2_000),
        ],
        proposal.proposal_id,
    )
    with pytest.raises(DBAPIError, match="below zero"):
        await conn.commit()


async def test_single_allocation_exceeding_budget_rejected(conn: AsyncConnection) -> None:
    mission = await seed_mission(conn, budget_minor=10_000)
    await post_journal(
        conn,
        mission,
        "allocate",
        [
            (mission.funding_account_id, "debit", 15_000),
            (mission.available_account_id, "credit", 15_000),
        ],
    )
    with pytest.raises(DBAPIError, match="allocations 15000 exceed mandate budget 10000"):
        await conn.commit()


async def test_cumulative_allocations_cannot_exceed_mandate_budget(
    conn: AsyncConnection,
) -> None:
    """Invariant-matrix row 1 reaches the allocation-specific rule 7."""
    mission = await seed_mission(conn, budget_minor=10_000)
    await allocate_pool(conn, mission, 6_000)  # fine
    await post_journal(
        conn,
        mission,
        "allocate",
        [
            (mission.funding_account_id, "debit", 7_000),
            (mission.available_account_id, "credit", 7_000),
        ],
    )
    with pytest.raises(DBAPIError, match=r"allocations 13000 exceed mandate budget 10000"):
        await conn.commit()


async def test_late_journal_line_in_same_transaction_is_revalidated(
    conn: AsyncConnection,
) -> None:
    """A line added after the journal row cannot evade deferred validation."""
    mission = await seed_mission(conn)
    journal_id = await post_journal(
        conn,
        mission,
        "allocate",
        [
            (mission.funding_account_id, "debit", 1_000),
            (mission.available_account_id, "credit", 1_000),
        ],
    )
    await conn.execute(
        text(
            "INSERT INTO journal_lines"
            " (journal_id, line_no, account_id, direction, amount_minor)"
            " VALUES (:journal, 3, :account, 'credit', 999999)"
        ),
        {"journal": journal_id, "account": mission.available_account_id},
    )
    with pytest.raises(DBAPIError, match="unbalanced"):
        await conn.commit()


async def test_late_journal_line_in_later_transaction_is_revalidated(
    conn: AsyncConnection,
) -> None:
    """The review reproduction: a committed journal rejects a later line."""
    mission = await seed_mission(conn)
    journal_id = await post_journal(
        conn,
        mission,
        "allocate",
        [
            (mission.funding_account_id, "debit", 1_000),
            (mission.available_account_id, "credit", 1_000),
        ],
    )
    await conn.commit()
    await conn.execute(
        text(
            "INSERT INTO journal_lines"
            " (journal_id, line_no, account_id, direction, amount_minor)"
            " VALUES (:journal, 3, :account, 'credit', 999999)"
        ),
        {"journal": journal_id, "account": mission.available_account_id},
    )
    with pytest.raises(DBAPIError, match="unbalanced"):
        await conn.commit()


async def test_transfer_requires_distinct_source_and_target_pools(
    conn: AsyncConnection,
) -> None:
    mission = await seed_mission(conn)
    await allocate_pool(conn, mission, 1_000)
    await post_journal(
        conn,
        mission,
        "transfer",
        [
            (mission.available_account_id, "debit", 100),
            (mission.available_account_id, "credit", 100),
        ],
    )
    with pytest.raises(DBAPIError, match="distinct source and target pools"):
        await conn.commit()


async def test_valid_lifecycle_journals_commit(conn: AsyncConnection) -> None:
    """Sanity: the §5 matrix's happy path posts cleanly end to end."""
    mission = await seed_mission(conn, budget_minor=10_000)
    await allocate_pool(conn, mission, 5_000)
    proposal = await seed_proposal(conn, mission)
    await post_journal(
        conn,
        mission,
        "reserve",
        [
            (mission.available_account_id, "debit", 1_200),
            (mission.reserved_account_id, "credit", 1_200),
        ],
        proposal.proposal_id,
    )
    await conn.commit()
    await post_journal(
        conn,
        mission,
        "commit",
        [
            (mission.reserved_account_id, "debit", 1_200),
            (mission.spent_account_id, "credit", 1_200),
        ],
        proposal.proposal_id,
    )
    await conn.commit()
    balance = (
        await conn.execute(
            text("SELECT balance_minor FROM account_balances WHERE account_id = :a"),
            {"a": mission.spent_account_id},
        )
    ).scalar_one()
    assert balance == 1_200
