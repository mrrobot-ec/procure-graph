"""Financial history immutability: append-only triggers + app_rw REVOKEs."""

from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncConnection

from procuregraph.infrastructure.db.schema_notes import APP_RW_ROLE, APPEND_ONLY_TABLES

from .seeding import allocate_pool, seed_mission, seed_proposal


async def test_app_rw_destructive_privileges_on_history_tables(conn: AsyncConnection) -> None:
    """Effective privileges include PUBLIC grants and inherited roles."""
    for table_name in APPEND_ONLY_TABLES:
        for privilege in ("UPDATE", "DELETE", "TRUNCATE"):
            has_privilege = (
                await conn.execute(
                    text("SELECT has_table_privilege(:role, :table, :privilege)"),
                    {
                        "role": APP_RW_ROLE,
                        "table": f"public.{table_name}",
                        "privilege": privilege,
                    },
                )
            ).scalar_one()
            assert has_privilege is (table_name == "prompt_versions" and privilege == "UPDATE")


async def test_journal_line_update_and_delete_rejected(conn: AsyncConnection) -> None:
    """Trigger-level protection — rejected even for the table owner."""
    mission = await seed_mission(conn)
    await allocate_pool(conn, mission, 1_000)
    with pytest.raises(DBAPIError, match="append-only"):
        await conn.execute(text("UPDATE journal_lines SET amount_minor = 1 WHERE line_no = 1"))
    await conn.rollback()
    with pytest.raises(DBAPIError, match="append-only"):
        await conn.execute(text("DELETE FROM journal_lines WHERE line_no = 1"))
    await conn.rollback()
    with pytest.raises(DBAPIError, match="append-only"):
        await conn.execute(text("UPDATE journals SET reason = 'transfer'"))
    await conn.rollback()


@pytest.mark.parametrize(
    ("table_name", "update_column"),
    [
        ("journals", "reason"),
        ("journal_lines", "line_no"),
        ("events", "type"),
        ("policy_evaluations", "id"),
        ("approval_decisions", "id"),
    ],
)
@pytest.mark.parametrize("operation", ["UPDATE", "DELETE", "TRUNCATE"])
async def test_destructive_history_operations_rejected_as_app_rw(
    app_conn: AsyncConnection,
    table_name: str,
    update_column: str,
    operation: str,
) -> None:
    # Identifiers come exclusively from the fixed parametrization above.
    if operation == "UPDATE":
        statement = f"UPDATE {table_name} SET {update_column} = {update_column} WHERE FALSE"  # noqa: S608 - SQL identifiers come from the fixed test table catalog
    elif operation == "DELETE":
        statement = f"DELETE FROM {table_name} WHERE FALSE"  # noqa: S608 - SQL identifiers come from the fixed test table catalog
    else:
        statement = f"TRUNCATE {table_name}"
    with pytest.raises(ProgrammingError, match="permission denied"):
        await app_conn.execute(text(statement))
    await app_conn.rollback()


async def test_verdict_history_append_only(conn: AsyncConnection) -> None:
    """policy_evaluations and approval_decisions reject UPDATE/DELETE (trigger)."""
    mission = await seed_mission(conn)
    proposal = await seed_proposal(conn, mission)
    evaluation_id = str(uuid4())
    await conn.execute(
        text(
            "INSERT INTO policy_evaluations (id, proposal_id, proposal_version,"
            " policy_version, policy_hash, input_digest, verdict, rule_results)"
            " VALUES (:id, :p, 1, 'v1', 'hash', 'digest', 'allow', '[]'::jsonb)"
        ),
        {"id": evaluation_id, "p": proposal.proposal_id},
    )
    await conn.execute(
        text(
            "INSERT INTO approval_decisions (id, proposal_id, proposal_version,"
            " approver, decision, merchant_amount_digest)"
            " VALUES (:id, :p, 1, 'ops@example.test', 'approved', 'digest')"
        ),
        {"id": str(uuid4()), "p": proposal.proposal_id},
    )
    await conn.commit()
    with pytest.raises(DBAPIError, match="append-only"):
        await conn.execute(
            text("UPDATE policy_evaluations SET verdict = 'block' WHERE id = :id"),
            {"id": evaluation_id},
        )
    await conn.rollback()
    with pytest.raises(DBAPIError, match="append-only"):
        await conn.execute(
            text("DELETE FROM approval_decisions WHERE proposal_id = :p"),
            {"p": proposal.proposal_id},
        )
    await conn.rollback()
