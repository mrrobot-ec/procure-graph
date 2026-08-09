"""Named low-level schema artifacts required by design/02."""

from uuid import uuid4

import pytest
from sqlalchemy import create_engine, pool, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from .seeding import seed_mission


async def test_event_hash_must_be_exactly_32_bytes(conn: AsyncConnection) -> None:
    mission = await seed_mission(conn)
    with pytest.raises(IntegrityError, match="events_hash_check"):
        await conn.execute(
            text(
                "INSERT INTO events (mission_id, seq, type, payload, hash)"
                " VALUES (:mission, 1, 'test.event', '{}'::jsonb, :hash)"
            ),
            {"mission": mission.mission_id, "hash": b"too-short"},
        )
    await conn.rollback()


async def test_event_causation_identity_is_unique_within_a_mission(
    conn: AsyncConnection,
) -> None:
    mission = await seed_mission(conn)
    values = {
        "mission": mission.mission_id,
        "causation": "record-injection-flags:stable",
        "hash": b"\x02" * 32,
    }
    await conn.execute(
        text(
            "INSERT INTO events (mission_id, seq, type, causation_id, payload, hash)"
            " VALUES (:mission, 1, 'injection.flagged', :causation, '{}'::jsonb, :hash)"
        ),
        values,
    )
    with pytest.raises(IntegrityError, match="uq_events_mission_causation"):
        await conn.execute(
            text(
                "INSERT INTO events (mission_id, seq, type, causation_id, payload, hash)"
                " VALUES (:mission, 2, 'injection.flagged', :causation, '{}'::jsonb, :hash)"
            ),
            values,
        )
    await conn.rollback()


def test_event_insert_notifies_events_channel(migrated_database: str) -> None:
    engine = create_engine(migrated_database, poolclass=pool.NullPool)
    mission_id = str(uuid4())
    try:
        with engine.connect() as listener, engine.connect() as producer:
            listener.execute(text("LISTEN events"))
            listener.commit()
            producer.execute(
                text(
                    "INSERT INTO mandates (id, status, raw_prompt, budget_minor)"
                    " VALUES (:mission, 'active', 'notify test', 1000)"
                ),
                {"mission": mission_id},
            )
            event_id = producer.execute(
                text(
                    "INSERT INTO events (mission_id, seq, type, payload, hash)"
                    " VALUES (:mission, 1, 'test.event', '{}'::jsonb, :hash) RETURNING id"
                ),
                {"mission": mission_id, "hash": b"\x01" * 32},
            ).scalar_one()
            producer.commit()

            raw_connection = listener.connection.driver_connection
            assert raw_connection is not None
            notifications = list(raw_connection.notifies(timeout=2.0, stop_after=1))
            assert [(item.channel, item.payload) for item in notifications] == [
                ("events", str(event_id))
            ]
    finally:
        engine.dispose()
