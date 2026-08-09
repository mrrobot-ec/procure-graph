"""Durable reconciliation-job SQL decisions."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from procuregraph.domain.shared.ids import AttemptId, MissionId
from procuregraph.infrastructure.db.reconciliation_jobs import (
    SqlReconciliationJobs,
    enqueue_reconciliation_job,
)


class Result:
    def __init__(self, value=None, rows=None) -> None:
        self.value = value
        self.rows = rows or []

    def scalar_one_or_none(self):
        return self.value

    def mappings(self):
        return self

    def all(self):
        return self.rows


class Session:
    def __init__(self, results) -> None:
        self.results = list(results)
        self.statements = []

    async def execute(self, statement):
        self.statements.append(statement)
        return self.results.pop(0) if self.results else Result()

    async def scalar(self, statement):
        self.statements.append(statement)
        result = self.results.pop(0)
        return result.value

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return None

    def begin(self):
        return self


def sessions(session):
    return lambda: session


async def test_enqueue_is_one_upsert_statement() -> None:
    session = Session([])
    await enqueue_reconciliation_job(session, AttemptId(UUID(int=1)), MissionId(UUID(int=2)))  # type: ignore[arg-type]
    assert len(session.statements) == 1


async def test_claim_maps_rows_and_agent_lookup() -> None:
    session = Session(
        [
            Result(rows=[{"attempt_id": UUID(int=1), "mission_id": UUID(int=2)}]),
            Result(value=UUID(int=3)),
        ]
    )
    jobs = SqlReconciliationJobs(sessions(session))  # type: ignore[arg-type]

    (job,) = await jobs.claim(UUID(int=4), datetime(2026, 8, 5, tzinfo=UTC), 10)
    assert job.attempt_id == AttemptId(UUID(int=1))
    assert await jobs.agent_for(job.mission_id) == UUID(int=3)


async def test_complete_and_retry_are_owner_fenced() -> None:
    attempt = AttemptId(UUID(int=1))
    owner = UUID(int=2)
    session = Session([Result(value=UUID(int=1)), Result(value=None)])
    jobs = SqlReconciliationJobs(sessions(session))  # type: ignore[arg-type]

    assert await jobs.complete(attempt, owner)
    assert not await jobs.retry(attempt, owner, "x" * 600)
