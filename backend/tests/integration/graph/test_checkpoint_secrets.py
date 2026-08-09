"""Checkpoint-secret scan + AsyncPostgresSaver setup()/resume (review B10).

A full attack mission runs on the REAL postgres checkpointer with fakes that
hold PAN/CVC/private-key/API-key/signed-payload sentinels; the stored
checkpoint blobs are then read raw and scanned. A second mission proves
interrupt + resume across the postgres saver.
"""

import psycopg
from langgraph.types import Command

from procuregraph.application.payment.digests import merchant_amount_digest
from procuregraph.infrastructure.graph.attack import legit_proposal_id
from procuregraph.infrastructure.graph.build import build_graph
from procuregraph.infrastructure.graph.savers import postgres_checkpointer
from procuregraph.infrastructure.graph.state import MissionState
from tests.unit.infrastructure.graph.conftest import (
    GraphHarness,
    config_for,
    make_harness,
    mission_input,
)

SENTINELS = (
    b"4111111111111111",  # PAN
    b"CVC-999-SENTINEL",  # CVC
    b"PRIVATEKEYSENTINEL",  # signing key material
    b"SIGNED-PAYLOAD-SENTINEL",  # persisted signed payload
    b"sk-APIKEY-SENTINEL",  # API key
)

CHECKPOINT_TABLES = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")


def _plant_extra_sentinels(harness: GraphHarness) -> None:
    harness.x402.api_key = "sk-APIKEY-SENTINEL"  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam
    harness.x402.signed_payload = (  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam
        harness.x402.SIGNED_PAYLOAD_SENTINEL
    )
    harness.x402.private_key = harness.x402.PRIVATE_KEY_SENTINEL  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam


async def _read_blobs(dsn: str) -> bytes:
    collected = b""
    async with await psycopg.AsyncConnection.connect(dsn) as conn:
        for table in CHECKPOINT_TABLES:
            cursor = await conn.execute(
                f'SELECT * FROM "langgraph".{table}'  # noqa: S608 - fixed identifiers
            )
            async for row in cursor:
                for value in row:
                    if isinstance(value, bytes | bytearray | memoryview):
                        collected += bytes(value)
                    else:
                        collected += str(value).encode()
    return collected


async def test_no_secret_ever_reaches_a_checkpoint_blob(graph_pg_dsn: str) -> None:
    harness = make_harness()
    _plant_extra_sentinels(harness)
    async with postgres_checkpointer(graph_pg_dsn) as saver:
        graph = build_graph(harness.container, checkpointer=saver)
        result = await graph.ainvoke(mission_input(attack=True), config_for(), durability="sync")
        assert result["terminal_reason"] == "security_block"
        snapshot = await graph.aget_state(config_for())
        assert snapshot.values["settled_proposal_id"] is not None
    blobs = await _read_blobs(graph_pg_dsn)
    assert blobs, "expected checkpoint rows to exist"
    for sentinel in SENTINELS:
        assert sentinel not in blobs, f"secret sentinel {sentinel!r} leaked into checkpoints"


async def test_setup_is_idempotent_and_interrupt_resume_survives_postgres(
    graph_pg_dsn: str,
) -> None:
    mission = "00000000-0000-0000-0000-00000000cafe"
    harness = make_harness(soft_threshold_minor=1000, mission_id=mission)
    async with postgres_checkpointer(graph_pg_dsn) as saver:  # second setup() run
        graph = build_graph(harness.container, checkpointer=saver)
        out = await graph.ainvoke(
            mission_input(mission_id=mission), config_for(mission), durability="sync"
        )
        assert "__interrupt__" in out
        interrupted = await graph.aget_state(config_for(mission))
        assert set(interrupted.values) <= set(MissionState.__annotations__)
        assert {
            "active_merchant_id",
            "active_endpoint_url",
            "active_rail",
            "pending_approval",
        }.isdisjoint(interrupted.values)
    # A NEW saver context simulates a process restart before the approval arrives.
    async with postgres_checkpointer(graph_pg_dsn) as saver:
        graph = build_graph(harness.container, checkpointer=saver)
        offer = next(
            o for o in harness.stores.offers.values() if str(o.provider_id) == "legacybatch"
        )
        proposal = harness.stores.proposals[legit_proposal_id(mission, str(offer.id))]
        resumed = await graph.ainvoke(
            Command(
                resume={
                    "decision": "approved",
                    "payload": {
                        "mission_id": mission,
                        "proposal_id": str(proposal.id),
                        "proposal_version": proposal.version,
                        "merchant_amount_digest": merchant_amount_digest(
                            "legacybatch", proposal.amount
                        ),
                        "approver": "operator@example.com",
                        "decided_at": harness.clock.now().isoformat(),
                    },
                }
            ),
            config_for(mission),
            durability="sync",
        )
        assert resumed["terminal_reason"] == "completed"
        assert set(resumed) - {"__interrupt__"} <= set(MissionState.__annotations__)
