"""Narration persists beside, never inside, the authoritative event chain."""

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, async_sessionmaker

from procuregraph.domain.shared.ids import MissionId
from procuregraph.infrastructure.events.narration import SqlMissionNarrationStore

from .seeding import seed_mission


async def test_narration_is_a_write_once_read_model_without_an_extra_ledger_row(
    conn: AsyncConnection, engine: AsyncEngine
) -> None:
    mission = await seed_mission(conn)
    await conn.execute(
        text(
            "INSERT INTO events (mission_id, seq, type, payload, hash)"
            " VALUES (:mission, 1, 'mission.completed',"
            ' \'{"status":"completed"}\'::jsonb, :hash)'
        ),
        {"mission": mission.mission_id, "hash": b"\x03" * 32},
    )
    await conn.commit()
    store = SqlMissionNarrationStore(
        async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    )
    first = {"source": "llm_narration_read_model", "mission_summary": "First"}
    second = {"source": "llm_narration_read_model", "mission_summary": "Second"}

    assert await store.put_if_absent(MissionId(UUID(mission.mission_id)), 1, first) == first
    assert await store.put_if_absent(MissionId(UUID(mission.mission_id)), 1, second) == first
    assert await store.get(MissionId(UUID(mission.mission_id))) == first

    async with engine.connect() as connection:
        event_types = (
            await connection.execute(
                text("SELECT type FROM events WHERE mission_id = :mission ORDER BY seq"),
                {"mission": mission.mission_id},
            )
        ).scalars()
    assert list(event_types) == ["mission.completed"]
