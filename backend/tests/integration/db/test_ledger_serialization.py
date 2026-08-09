"""Ledger appends stay gapless + hash-chained under concurrency.

Two asyncio sessions append to the same mission through the ledger_heads
FOR UPDATE protocol; the row lock serializes them, so seqs come out gapless
and each event chains onto the previous hash. UNIQUE(mission_id, seq) is the
backstop this protocol makes unnecessary to hit.
"""

import asyncio
import hashlib

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from .seeding import seed_mission


async def _append_event(engine: AsyncEngine, mission_id: str) -> int:
    async with engine.connect() as conn:
        head = (
            await conn.execute(
                text(
                    "SELECT last_seq, last_hash FROM ledger_heads WHERE mission_id = :m FOR UPDATE"
                ),
                {"m": mission_id},
            )
        ).one()
        await asyncio.sleep(0.05)  # hold the lock long enough to force overlap
        next_seq = int(head.last_seq) + 1
        new_hash = hashlib.sha256(f"{mission_id}:{next_seq}".encode()).digest()
        await conn.execute(
            text(
                "INSERT INTO events (mission_id, seq, type, payload, prev_hash, hash)"
                " VALUES (:m, :s, 'ledger.test', '{}'::jsonb, :prev, :hash)"
            ),
            {"m": mission_id, "s": next_seq, "prev": bytes(head.last_hash), "hash": new_hash},
        )
        await conn.execute(
            text("UPDATE ledger_heads SET last_seq = :s, last_hash = :hash WHERE mission_id = :m"),
            {"s": next_seq, "hash": new_hash, "m": mission_id},
        )
        await conn.commit()
        return next_seq


async def test_concurrent_appends_are_gapless_and_chained(
    conn: AsyncConnection, engine: AsyncEngine
) -> None:
    mission = await seed_mission(conn)
    await conn.commit()

    seqs = await asyncio.gather(
        _append_event(engine, mission.mission_id),
        _append_event(engine, mission.mission_id),
    )
    assert sorted(seqs) == [1, 2]  # gapless, no unique-violation retry needed

    rows = (
        await conn.execute(
            text("SELECT seq, prev_hash, hash FROM events WHERE mission_id = :m ORDER BY seq"),
            {"m": mission.mission_id},
        )
    ).all()
    assert [row.seq for row in rows] == [1, 2]
    assert bytes(rows[0].prev_hash) == b""  # chain starts at the empty head hash
    assert bytes(rows[1].prev_hash) == bytes(rows[0].hash)  # unbroken chain

    last_seq = (
        await conn.execute(
            text("SELECT last_seq FROM ledger_heads WHERE mission_id = :m"),
            {"m": mission.mission_id},
        )
    ).scalar_one()
    assert last_seq == 2
