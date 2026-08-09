"""Seed helpers: build the minimal row graph the invariant tests exercise.

Every helper generates fresh UUIDs so tests never collide in the shared
session database.
"""

from dataclasses import dataclass
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


@dataclass(frozen=True)
class MissionSeed:
    mission_id: str
    budget_minor: int
    pool_id: str
    funding_account_id: str
    available_account_id: str
    reserved_account_id: str
    spent_account_id: str


@dataclass(frozen=True)
class ProposalSeed:
    mission: MissionSeed
    provider_id: str
    task_id: str
    proposal_id: str


async def seed_mission(conn: AsyncConnection, budget_minor: int = 10_000) -> MissionSeed:
    """Mandate + one purchase pool + funding/available/reserved/spent accounts + ledger head."""
    seed = MissionSeed(
        mission_id=str(uuid4()),
        budget_minor=budget_minor,
        pool_id=str(uuid4()),
        funding_account_id=str(uuid4()),
        available_account_id=str(uuid4()),
        reserved_account_id=str(uuid4()),
        spent_account_id=str(uuid4()),
    )
    await conn.execute(
        text(
            "INSERT INTO mandates (id, status, raw_prompt, budget_minor)"
            " VALUES (:id, 'active', 'seeded mission', :budget)"
        ),
        {"id": seed.mission_id, "budget": budget_minor},
    )
    await conn.execute(
        text("INSERT INTO ledger_heads (mission_id) VALUES (:m)"),
        {"m": seed.mission_id},
    )
    await conn.execute(
        text(
            "INSERT INTO budget_pools (id, mission_id, pool_key, kind, allocated_minor)"
            " VALUES (:id, :m, 'purchase', 'purchase', :alloc)"
        ),
        {"id": seed.pool_id, "m": seed.mission_id, "alloc": budget_minor},
    )
    await conn.execute(
        text(
            "INSERT INTO accounts (id, mission_id, pool_id, kind) VALUES"
            " (:funding, :m, NULL, 'funding'),"
            " (:available, :m, :pool, 'available'),"
            " (:reserved, :m, :pool, 'reserved'),"
            " (:spent, :m, :pool, 'spent')"
        ),
        {
            "funding": seed.funding_account_id,
            "available": seed.available_account_id,
            "reserved": seed.reserved_account_id,
            "spent": seed.spent_account_id,
            "m": seed.mission_id,
            "pool": seed.pool_id,
        },
    )
    return seed


async def seed_proposal(
    conn: AsyncConnection, mission: MissionSeed, amount_minor: int = 1_200
) -> ProposalSeed:
    """Provider + purchase task + a proposed payment_proposal for the mission."""
    seed = ProposalSeed(
        mission=mission,
        provider_id=f"prov-{uuid4()}",
        task_id=str(uuid4()),
        proposal_id=str(uuid4()),
    )
    await conn.execute(
        text(
            "INSERT INTO providers (id, name, rail, category, endpoint_url)"
            " VALUES (:id, 'Seeded Provider', 'rain_card', 'ticketing', 'http://provider.test')"
        ),
        {"id": seed.provider_id},
    )
    await conn.execute(
        text(
            "INSERT INTO procurement_tasks (id, mission_id, kind, provider_id, status)"
            " VALUES (:id, :m, 'purchase', :prov, 'running')"
        ),
        {"id": seed.task_id, "m": mission.mission_id, "prov": seed.provider_id},
    )
    await conn.execute(
        text(
            "INSERT INTO payment_proposals"
            " (id, mission_id, pool_id, task_id, provider_id, rail, amount_minor, state)"
            " VALUES (:id, :m, :pool, :task, :prov, 'rain_card', :amount, 'proposed')"
        ),
        {
            "id": seed.proposal_id,
            "m": mission.mission_id,
            "pool": mission.pool_id,
            "task": seed.task_id,
            "prov": seed.provider_id,
            "amount": amount_minor,
        },
    )
    return seed


async def post_journal(
    conn: AsyncConnection,
    mission: MissionSeed,
    reason: str,
    lines: list[tuple[str, str, int]],
    proposal_id: str | None = None,
) -> int:
    """Insert one journal + its lines (validation fires at COMMIT); returns journal id."""
    journal_id = (
        await conn.execute(
            text(
                "INSERT INTO journals (mission_id, reason, proposal_id, idempotency_key)"
                " VALUES (:m, :reason, :proposal, :key) RETURNING id"
            ),
            {
                "m": mission.mission_id,
                "reason": reason,
                "proposal": proposal_id,
                "key": f"jrn-{uuid4()}",
            },
        )
    ).scalar_one()
    for line_no, (account_id, direction, amount) in enumerate(lines, start=1):
        await conn.execute(
            text(
                "INSERT INTO journal_lines"
                " (journal_id, line_no, account_id, direction, amount_minor)"
                " VALUES (:j, :n, :a, :d, :amt)"
            ),
            {"j": journal_id, "n": line_no, "a": account_id, "d": direction, "amt": amount},
        )
    return int(journal_id)


async def allocate_pool(conn: AsyncConnection, mission: MissionSeed, amount: int) -> None:
    """Post a valid allocate journal (funding debit -> available credit) and commit."""
    await post_journal(
        conn,
        mission,
        "allocate",
        [
            (mission.funding_account_id, "debit", amount),
            (mission.available_account_id, "credit", amount),
        ],
    )
    await conn.commit()


async def seed_agent_with_prompt(conn: AsyncConnection) -> tuple[str, str]:
    """Agent definition + one prompt version; returns (agent_id, prompt_version_id)."""
    agent_id = str(uuid4())
    prompt_id = str(uuid4())
    await conn.execute(
        text(
            "INSERT INTO agent_definitions (id, name, description, status)"
            " VALUES (:id, :name, 'seeded agent', 'draft')"
        ),
        {"id": agent_id, "name": f"agent-{uuid4()}"},
    )
    await conn.execute(
        text(
            "INSERT INTO prompt_versions"
            " (id, agent_id, version, content, content_hash, boilerplate_hash)"
            " VALUES (:id, :agent, 1, 'You are the buyer role.', 'hash-1', 'bp-1')"
        ),
        {"id": prompt_id, "agent": agent_id},
    )
    return agent_id, prompt_id
