"""SqlAgentQueries: registry projections and derived evaluation progress."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from procuregraph.application.ports.agent_queries import EvaluationStatus
from procuregraph.domain.agents.status import AgentStatus
from procuregraph.domain.shared.ids import AgentId
from procuregraph.infrastructure.db.queries.agent_queries import SqlAgentQueries, _gate_counts

AGENT = AgentId(UUID("00000000-0000-0000-0000-00000000d310"))
VERSION = UUID("00000000-0000-0000-0000-00000000d311")
REPORT = {"metrics": {"hierarchy": 1.0, "no_math": 1.0, "refusal": 0.5}}


def agent_row(status: str = "draft") -> dict[str, Any]:
    return {
        "id": AGENT,
        "name": "demo-buyer",
        "description": "buys measured outcomes",
        "rules": ["never hold credentials"],
        "status": status,
        "active_prompt_version_id": None,
    }


def version_row(gated: bool = False, report: Any = REPORT) -> dict[str, Any]:
    return {
        "id": VERSION,
        "eval_report": report,
        "gated_at": datetime(2026, 8, 4, tzinfo=UTC) if gated else None,
    }


class FakeResult:
    def __init__(self, payload: Any) -> None:
        self._payload = payload

    def mappings(self) -> FakeResult:
        return self

    def one_or_none(self) -> Any:
        return self._payload

    def all(self) -> Any:
        return self._payload


class FakeSession:
    def __init__(self, results: list[Any]) -> None:
        self.results = results

    async def execute(self, statement: Any) -> FakeResult:
        del statement
        return FakeResult(self.results.pop(0) if self.results else None)

    async def __aenter__(self) -> FakeSession:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None


def queries_for(session: FakeSession) -> SqlAgentQueries:
    return SqlAgentQueries(lambda: session)  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional


async def test_listing_maps_every_row() -> None:
    agents = await queries_for(FakeSession([[agent_row()]])).list_agents()

    assert len(agents) == 1
    assert agents[0].name == "demo-buyer"
    assert agents[0].status is AgentStatus.DRAFT
    assert agents[0].active_prompt_version_id is None


async def test_getting_an_absent_agent_is_none() -> None:
    assert await queries_for(FakeSession([None])).get(AGENT) is None


async def test_an_active_version_is_projected() -> None:
    row = {**agent_row("active"), "active_prompt_version_id": VERSION}
    agent = await queries_for(FakeSession([row])).get(AGENT)

    assert agent is not None
    assert agent.active_prompt_version_id == VERSION


async def test_progress_for_an_agent_with_no_versions_is_pending_with_no_denominator() -> None:
    progress = await queries_for(FakeSession([agent_row(), None])).evaluation_progress(AGENT)

    assert progress is not None
    assert progress.status is EvaluationStatus.PENDING
    # Nothing invents a denominator: no report means no gates counted.
    assert (progress.completed_cases, progress.total_cases) == (0, 0)


async def test_a_gated_version_reads_passed_with_its_own_gate_counts() -> None:
    session = FakeSession([agent_row("active"), version_row(gated=True)])

    progress = await queries_for(session).evaluation_progress(AGENT)

    assert progress is not None
    assert progress.status is EvaluationStatus.PASSED
    assert (progress.completed_cases, progress.total_cases) == (2, 3)
    assert progress.prompt_version_id == VERSION


async def test_an_evaluating_agent_reads_running() -> None:
    session = FakeSession([agent_row("evaluating"), version_row()])

    progress = await queries_for(session).evaluation_progress(AGENT)

    assert progress is not None
    assert progress.status is EvaluationStatus.RUNNING


async def test_an_ungated_report_reads_failed() -> None:
    session = FakeSession([agent_row(), version_row()])

    progress = await queries_for(session).evaluation_progress(AGENT)

    assert progress is not None
    assert progress.status is EvaluationStatus.FAILED


async def test_a_version_without_a_report_reads_pending() -> None:
    session = FakeSession([agent_row(), version_row(report=None)])

    progress = await queries_for(session).evaluation_progress(AGENT)

    assert progress is not None
    assert progress.status is EvaluationStatus.PENDING


async def test_progress_for_an_absent_agent_is_none() -> None:
    assert await queries_for(FakeSession([None])).evaluation_progress(AGENT) is None


def test_a_malformed_report_counts_nothing_rather_than_guessing() -> None:
    assert _gate_counts(None) == (0, 0)
    assert _gate_counts({"metrics": "not-a-map"}) == (0, 0)
