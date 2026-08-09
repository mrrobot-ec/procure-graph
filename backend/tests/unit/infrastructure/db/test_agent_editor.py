"""SqlAgentEditor: partial edits apply, and only DRAFT agents can be deleted."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from procuregraph.application.ports.agent_editor import AgentEdit
from procuregraph.domain.agents.status import AgentStatus
from procuregraph.domain.shared.ids import AgentId
from procuregraph.infrastructure.db.agent_editor import SqlAgentEditor, _values

AGENT = AgentId(UUID("00000000-0000-0000-0000-00000000d310"))
ROW = {
    "id": AGENT,
    "name": "demo-buyer",
    "description": "buys measured outcomes",
    "rules": ["never hold credentials"],
    "status": "draft",
    "active_prompt_version_id": None,
}


class FakeResult:
    def __init__(self, payload: Any) -> None:
        self._payload = payload

    def mappings(self) -> FakeResult:
        return self

    def one_or_none(self) -> Any:
        return self._payload

    def scalars(self) -> FakeResult:
        return self

    def all(self) -> Any:
        return self._payload


class FakeSession:
    def __init__(self, results: list[Any]) -> None:
        self.results = results
        self.statements: list[Any] = []

    async def execute(self, statement: Any) -> FakeResult:
        self.statements.append(statement)
        return FakeResult(self.results.pop(0) if self.results else None)

    def begin(self) -> FakeSession:
        return self

    async def __aenter__(self) -> FakeSession:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None


def editor_for(session: FakeSession) -> SqlAgentEditor:
    return SqlAgentEditor(lambda: session)  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional


async def test_an_edit_returns_the_updated_projection() -> None:
    session = FakeSession([None, ROW])

    agent = await editor_for(session).update(AGENT, AgentEdit("demo-buyer", None, None))

    assert agent is not None
    assert agent.name == "demo-buyer"
    assert agent.status is AgentStatus.DRAFT
    assert len(session.statements) == 2


async def test_an_empty_edit_reads_without_writing() -> None:
    session = FakeSession([ROW])

    agent = await editor_for(session).update(AGENT, AgentEdit(None, None, None))

    assert agent is not None
    assert len(session.statements) == 1


async def test_an_unknown_agent_is_none() -> None:
    assert await editor_for(FakeSession([None])).update(AGENT, AgentEdit(None, None, None)) is None


async def test_deleting_a_draft_reports_success() -> None:
    assert await editor_for(FakeSession([[AGENT]])).delete(AGENT) is True


async def test_deleting_a_non_draft_reports_nothing_deletable() -> None:
    # An agent that ever held spend authority is evidence; the router turns this
    # into a 404 rather than pretending a delete happened.
    assert await editor_for(FakeSession([[]])).delete(AGENT) is False


def test_only_provided_fields_are_written() -> None:
    assert _values(AgentEdit(None, "new", ("a", "b"))) == {
        "description": "new",
        "rules": ["a", "b"],
    }
