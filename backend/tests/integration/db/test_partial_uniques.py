"""Uniqueness guards: live attempts, credentials, approvals, idempotent external ops."""

from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from .seeding import ProposalSeed, seed_agent_with_prompt, seed_mission, seed_proposal


async def _insert_attempt(conn: AsyncConnection, proposal: ProposalSeed, status: str) -> None:
    await conn.execute(
        text(
            "INSERT INTO payment_attempts"
            " (id, proposal_id, mission_id, idempotency_key, status, request_digest)"
            " VALUES (:id, :p, :m, :key, :status, 'digest')"
        ),
        {
            "id": str(uuid4()),
            "p": proposal.proposal_id,
            "m": proposal.mission.mission_id,
            "key": f"att-{uuid4()}",
            "status": status,
        },
    )


async def test_one_live_attempt_per_proposal(conn: AsyncConnection) -> None:
    proposal = await seed_proposal(conn, await seed_mission(conn))
    await _insert_attempt(conn, proposal, "pending")
    await conn.commit()
    with pytest.raises(IntegrityError, match="one_live_attempt_per_proposal"):
        await _insert_attempt(conn, proposal, "submitted")
    await conn.rollback()
    await _insert_attempt(conn, proposal, "failed")  # failed attempts don't count as live
    await conn.commit()


async def test_one_credential_per_proposal_ever(conn: AsyncConnection) -> None:
    proposal = await seed_proposal(conn, await seed_mission(conn))
    insert = text(
        "INSERT INTO credentials (id, proposal_id, merchant_lock, limit_minor,"
        " expires_at, state)"
        " VALUES (:id, :p, 'mock-legacybatch', 1200, now() + interval '20 minutes', :state)"
    )
    await conn.execute(insert, {"id": str(uuid4()), "p": proposal.proposal_id, "state": "active"})
    await conn.commit()
    # FULL unique: even a retired credential blocks a replacement (design/02 §3).
    with pytest.raises(IntegrityError, match="credentials_proposal_id_key"):
        await conn.execute(
            insert, {"id": str(uuid4()), "p": proposal.proposal_id, "state": "retired"}
        )
    await conn.rollback()


async def test_one_terminal_approval_per_proposal_version(conn: AsyncConnection) -> None:
    proposal = await seed_proposal(conn, await seed_mission(conn))
    insert = text(
        "INSERT INTO approval_decisions (id, proposal_id, proposal_version, approver,"
        " decision, merchant_amount_digest)"
        " VALUES (:id, :p, 1, 'ops@example.test', :decision, 'digest')"
    )
    await conn.execute(
        insert, {"id": str(uuid4()), "p": proposal.proposal_id, "decision": "approved"}
    )
    await conn.commit()
    with pytest.raises(IntegrityError, match="one_terminal_approval_per_proposal_version"):
        await conn.execute(
            insert, {"id": str(uuid4()), "p": proposal.proposal_id, "decision": "rejected"}
        )
    await conn.rollback()


async def test_rail_operations_idempotency_unique(conn: AsyncConnection) -> None:
    proposal = await seed_proposal(conn, await seed_mission(conn))
    insert = text(
        "INSERT INTO rail_operations (id, rail, operation_type, proposal_id,"
        " idempotency_key, request_digest, status)"
        " VALUES (:id, 'rain', 'issue_card', :p, :key, 'digest', 'prepared')"
    )
    key = f"op-{uuid4()}"
    await conn.execute(insert, {"id": str(uuid4()), "p": proposal.proposal_id, "key": key})
    await conn.commit()
    with pytest.raises(IntegrityError, match="rail_operations"):
        await conn.execute(insert, {"id": str(uuid4()), "p": proposal.proposal_id, "key": key})
    await conn.rollback()


async def test_webhook_event_id_dedup(conn: AsyncConnection) -> None:
    insert = text(
        "INSERT INTO rain_webhook_events (event_id, payload_hash, status, payload)"
        " VALUES (:id, 'hash-1', 'received', '{}'::jsonb)"
    )
    event_id = f"wh-{uuid4()}"
    await conn.execute(insert, {"id": event_id})
    await conn.commit()
    with pytest.raises(IntegrityError, match="rain_webhook_events_pkey"):
        await conn.execute(insert, {"id": event_id})
    await conn.rollback()


async def test_idempotency_scope_key_primary_key(conn: AsyncConnection) -> None:
    insert = text(
        "INSERT INTO idempotency_keys (scope, key, request_hash, status, owner)"
        " VALUES ('create_mission', :key, 'fingerprint', 'in_progress', :owner)"
    )
    key = f"idem-{uuid4()}"
    await conn.execute(insert, {"key": key, "owner": uuid4()})
    await conn.commit()
    with pytest.raises(IntegrityError, match="idempotency_keys_pkey"):
        await conn.execute(insert, {"key": key, "owner": uuid4()})
    await conn.rollback()


@pytest.mark.parametrize(
    ("index_name", "first_kind", "duplicate_kind", "near_miss_kind"),
    [
        ("one_purchase_task_per_mission", "purchase", "purchase", "verification"),
        ("one_audition_task_per_provider", "audition", "audition", "verification"),
    ],
)
async def test_procurement_task_partial_uniques_and_near_misses(
    conn: AsyncConnection,
    index_name: str,
    first_kind: str,
    duplicate_kind: str,
    near_miss_kind: str,
) -> None:
    mission = await seed_mission(conn)
    provider_id = f"provider-{uuid4()}"
    await conn.execute(
        text(
            "INSERT INTO providers (id, name, rail, category, endpoint_url)"
            " VALUES (:id, 'provider', 'x402', 'data', 'https://example.test')"
        ),
        {"id": provider_id},
    )
    insert = text(
        "INSERT INTO procurement_tasks (id, mission_id, kind, provider_id, status)"
        " VALUES (:id, :mission, :kind, :provider, 'pending')"
    )
    base = {"mission": mission.mission_id, "provider": provider_id}
    await conn.execute(insert, base | {"id": str(uuid4()), "kind": first_kind})
    await conn.commit()
    with pytest.raises(IntegrityError, match=index_name):
        await conn.execute(insert, base | {"id": str(uuid4()), "kind": duplicate_kind})
    await conn.rollback()
    await conn.execute(insert, base | {"id": str(uuid4()), "kind": near_miss_kind})
    await conn.commit()


async def test_one_funding_account_per_mission_and_near_miss(
    conn: AsyncConnection,
) -> None:
    mission = await seed_mission(conn)
    await conn.commit()
    with pytest.raises(IntegrityError, match="one_funding_account_per_mission"):
        await conn.execute(
            text("INSERT INTO accounts (id, mission_id, kind) VALUES (:id, :mission, 'funding')"),
            {"id": str(uuid4()), "mission": mission.mission_id},
        )
    await conn.rollback()
    second_mission = await seed_mission(conn)
    await conn.commit()  # the same account kind is valid under a different mission
    assert second_mission.funding_account_id != mission.funding_account_id


async def test_one_account_per_pool_kind_and_near_miss(
    conn: AsyncConnection,
) -> None:
    mission = await seed_mission(conn)
    await conn.commit()
    insert = text(
        "INSERT INTO accounts (id, mission_id, pool_id, kind)"
        " VALUES (:id, :mission, :pool, 'available')"
    )
    with pytest.raises(IntegrityError, match="one_account_per_pool_kind"):
        await conn.execute(
            insert,
            {
                "id": str(uuid4()),
                "mission": mission.mission_id,
                "pool": mission.pool_id,
            },
        )
    await conn.rollback()
    other = await seed_mission(conn)
    await conn.commit()  # same kind on a different pool is the intended near-miss
    assert other.available_account_id != mission.available_account_id


@pytest.mark.parametrize("mission_scoped", [True, False])
async def test_active_spend_grant_partial_uniques_and_revoked_near_miss(
    conn: AsyncConnection, mission_scoped: bool
) -> None:
    agent_id, _ = await seed_agent_with_prompt(conn)
    mission_id = (await seed_mission(conn)).mission_id if mission_scoped else None
    index_name = "one_active_mission_grant" if mission_scoped else "one_active_org_grant"
    insert = text(
        "INSERT INTO spend_grants"
        " (id, agent_id, mission_id, max_per_task_minor, granted_by, revoked_at)"
        " VALUES (:id, :agent, :mission, 1000, 'ops@example.test', :revoked)"
    )
    base = {"agent": agent_id, "mission": mission_id}
    await conn.execute(insert, base | {"id": str(uuid4()), "revoked": None})
    await conn.commit()
    with pytest.raises(IntegrityError, match=index_name):
        await conn.execute(insert, base | {"id": str(uuid4()), "revoked": None})
    await conn.rollback()
    await conn.execute(insert, base | {"id": str(uuid4()), "revoked": "2026-08-04T00:00:00Z"})
    await conn.commit()


async def test_payment_attempt_idempotency_key_is_unique(
    conn: AsyncConnection,
) -> None:
    first = await seed_proposal(conn, await seed_mission(conn))
    second = await seed_proposal(conn, await seed_mission(conn))
    key = f"attempt-idempotency-{uuid4()}"
    insert = text(
        "INSERT INTO payment_attempts"
        " (id, proposal_id, mission_id, idempotency_key, status, request_digest)"
        " VALUES (:id, :proposal, :mission, :key, 'failed', 'digest')"
    )
    await conn.execute(
        insert,
        {
            "id": str(uuid4()),
            "proposal": first.proposal_id,
            "mission": first.mission.mission_id,
            "key": key,
        },
    )
    await conn.commit()
    with pytest.raises(IntegrityError, match="payment_attempts_idempotency_key_key"):
        await conn.execute(
            insert,
            {
                "id": str(uuid4()),
                "proposal": second.proposal_id,
                "mission": second.mission.mission_id,
                "key": key,
            },
        )
    await conn.rollback()
