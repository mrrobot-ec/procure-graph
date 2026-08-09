from datetime import UTC, datetime
from uuid import uuid4

from procuregraph.domain.shared.ids import AgentId, PromptVersionId
from procuregraph.infrastructure.db.queries.prompt_queries import SqlPromptQueries

from .conftest import FakeSession, FakeSessions


def _version_row(*, report=None):
    return {
        "id": uuid4(),
        "agent_id": uuid4(),
        "version": 3,
        "content_hash": "content-sha",
        "boilerplate_hash": "boilerplate-sha",
        "gated_at": datetime(2026, 8, 4, tzinfo=UTC),
        "eval_report": report,
    }


async def test_versions_and_report_mapping() -> None:
    row = _version_row(
        report={
            "metrics": {"accuracy": 1, "safety": 0.75},
            "determinism_runs": 5,
            "determinism_passes": 4,
            "raw": {"suite": "golden", "revision": 2},
        }
    )
    session = FakeSession(results=[[[row][0]], [[row][0]]])
    adapter = SqlPromptQueries(FakeSessions(session))

    version = (await adapter.list_versions(AgentId(row["agent_id"])))[0]
    report = await adapter.eval_report(PromptVersionId(row["id"]))

    assert version.version == 3
    assert report is not None
    assert report.metrics == {"accuracy": 1.0, "safety": 0.75}
    assert report.raw == {"suite": "golden", "revision": "2"}


async def test_report_missing_row_and_null_report_return_none() -> None:
    missing = SqlPromptQueries(FakeSessions(FakeSession(results=[[]])))
    assert await missing.eval_report(PromptVersionId(uuid4())) is None

    null = SqlPromptQueries(FakeSessions(FakeSession(results=[[_version_row()]])))
    assert await null.eval_report(PromptVersionId(uuid4())) is None
