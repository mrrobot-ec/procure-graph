"""prompt_versions immutability trigger + the composite active-prompt FK."""

from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from .seeding import seed_agent_with_prompt


async def test_content_update_rejected(conn: AsyncConnection) -> None:
    _, prompt_id = await seed_agent_with_prompt(conn)
    await conn.commit()
    with pytest.raises(DBAPIError, match="immutable except"):
        await conn.execute(
            text("UPDATE prompt_versions SET content = 'tampered' WHERE id = :id"),
            {"id": prompt_id},
        )
    await conn.rollback()


async def test_gated_at_null_to_value_allowed_but_only_once(conn: AsyncConnection) -> None:
    _, prompt_id = await seed_agent_with_prompt(conn)
    await conn.commit()
    await conn.execute(
        text(
            "UPDATE prompt_versions SET gated_at = now(),"
            " eval_report = '{\"pass\": true}'::jsonb WHERE id = :id"
        ),
        {"id": prompt_id},
    )
    await conn.commit()  # NULL -> value is the one legal transition
    with pytest.raises(DBAPIError, match="gated_at may only transition from NULL"):
        await conn.execute(
            text("UPDATE prompt_versions SET gated_at = now() WHERE id = :id"),
            {"id": prompt_id},
        )
    await conn.rollback()


async def test_prompt_version_delete_rejected(conn: AsyncConnection) -> None:
    _, prompt_id = await seed_agent_with_prompt(conn)
    await conn.commit()
    with pytest.raises(DBAPIError, match="append-only"):
        await conn.execute(text("DELETE FROM prompt_versions WHERE id = :id"), {"id": prompt_id})
    await conn.rollback()


async def test_active_prompt_must_belong_to_same_agent(conn: AsyncConnection) -> None:
    agent_a, _ = await seed_agent_with_prompt(conn)
    _, prompt_b = await seed_agent_with_prompt(conn)
    await conn.commit()
    with pytest.raises(IntegrityError, match="active_prompt_same_agent"):
        await conn.execute(
            text("UPDATE agent_definitions SET active_prompt_version_id = :p WHERE id = :a"),
            {"p": prompt_b, "a": agent_a},
        )
    await conn.rollback()


async def test_agent_version_unique(conn: AsyncConnection) -> None:
    agent_id, _ = await seed_agent_with_prompt(conn)
    await conn.commit()
    with pytest.raises(IntegrityError, match="prompt_versions_agent_id_version_key"):
        await conn.execute(
            text(
                "INSERT INTO prompt_versions"
                " (id, agent_id, version, content, content_hash, boilerplate_hash)"
                " VALUES (:id, :agent, 1, 'duplicate v1', 'hash-2', 'bp-1')"
            ),
            {"id": str(uuid4()), "agent": agent_id},
        )
    await conn.rollback()
