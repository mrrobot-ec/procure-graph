"""Seed the demo catalog: providers, scoring-policy reference, DEMO-FIXTURE agent.

Idempotent bootstrap (design/02): stable ids + ON CONFLICT DO NOTHING + replay-
safe use cases make a second run a no-op. Run:

    cd backend && uv run python ../scripts/seed_demo.py
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from procuregraph.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork
from procuregraph.infrastructure.seeds import (
    NullEventPublisher,
    SystemClock,
    load_demo_agent_fixture,
    scoring_policy,
    seed_demo_agent,
    seed_providers,
)

_REPO_ROOT = Path(__file__).resolve().parents[1]
_DEMO_AGENT_DIR = _REPO_ROOT / "evals" / "demo_agent"
_DEFAULT_DATABASE_URL = "postgresql+psycopg://app_rw:app_rw@localhost:5432/procuregraph"


async def _run() -> int:
    database_url = os.environ.get("DATABASE_URL", _DEFAULT_DATABASE_URL)
    engine = create_async_engine(database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        providers = await seed_providers(engine, os.environ)
        agent = await seed_demo_agent(
            uow=lambda: SqlAlchemyUnitOfWork(sessions),
            clock=SystemClock(),
            publisher=NullEventPublisher(),
            fixture=load_demo_agent_fixture(_DEMO_AGENT_DIR),
        )
    finally:
        await engine.dispose()
    policy = scoring_policy()
    sys.stdout.write(
        "seed_demo complete\n"
        f"  providers inserted: {list(providers.inserted)}\n"
        f"  providers existing: {list(providers.existing)}\n"
        f"  demo agent: {agent.agent_id} (created={agent.created_agent},"
        f" generated={agent.generated_prompt}, report={agent.wrote_report},"
        f" activated_now={agent.activated_now})\n"
        f"  scoring policy: {policy.version} {policy.content_hash[:16]}…\n"
    )
    return 0


def main() -> int:
    """Entry point; safe to run twice — the second run reports a no-op."""
    return asyncio.run(_run())


if __name__ == "__main__":
    raise SystemExit(main())
