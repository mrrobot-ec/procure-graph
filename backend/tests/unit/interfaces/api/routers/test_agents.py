"""Agent CRUD, prompt lifecycle, freeze, and evaluation-progress HTTP behavior."""

from dataclasses import replace
from uuid import UUID

from procuregraph.application.agents.activate_prompt_version import (
    ActivatePromptVersionResult,
)
from procuregraph.application.agents.create_agent import CreateAgentResult
from procuregraph.application.agents.freeze_agent import FreezeAgentResult
from procuregraph.application.agents.generate_prompt_version import (
    GeneratePromptVersionResult,
)
from procuregraph.application.ports.agent_queries import (
    AgentReadModel,
    EvaluationProgressReadModel,
    EvaluationStatus,
)
from procuregraph.domain.agents.status import AgentStatus
from procuregraph.domain.shared.ids import AgentId, PromptVersionId
from procuregraph.interfaces.api.routers.agents import router

from .conftest import client_for

AGENT = UUID("11111111-1111-4111-8111-111111111111")
PROMPT = UUID("22222222-2222-4222-8222-222222222222")
MISSION = UUID("33333333-3333-4333-8333-333333333333")
READ_MODEL = AgentReadModel(
    AgentId(AGENT),
    "auditor",
    "review evidence",
    ("cite sources",),
    AgentStatus.DRAFT,
)


class FakeAgentQueries:
    def __init__(self) -> None:
        self.agent: AgentReadModel | None = READ_MODEL
        self.progress: EvaluationProgressReadModel | None = EvaluationProgressReadModel(
            AgentId(AGENT), EvaluationStatus.RUNNING, 2, 5, PromptVersionId(PROMPT)
        )

    async def list_agents(self):
        return () if self.agent is None else (self.agent,)

    async def get(self, _agent_id):
        return self.agent

    async def evaluation_progress(self, _agent_id):
        return self.progress


class FakeCreate:
    def __init__(self) -> None:
        self.commands = []

    async def execute(self, command):
        self.commands.append(command)
        return CreateAgentResult(AgentId(AGENT), replayed=False)


class FakeGenerate:
    def __init__(self) -> None:
        self.commands = []

    async def execute(self, command):
        self.commands.append(command)
        return GeneratePromptVersionResult(PromptVersionId(PROMPT), 1, "boilerplate-hash")


class FakeActivate:
    def __init__(self) -> None:
        self.commands = []

    async def execute(self, command):
        self.commands.append(command)
        return ActivatePromptVersionResult(True, replayed=False)


class FakeFreeze:
    def __init__(self) -> None:
        self.commands = []

    async def execute(self, command):
        self.commands.append(command)
        return FreezeAgentResult(True, True, replayed=False)


class FakeEditor:
    def __init__(self) -> None:
        self.agent: AgentReadModel | None = READ_MODEL
        self.edits = []
        self.deleted = []

    async def update(self, agent_id, edit):
        self.edits.append((agent_id, edit))
        if self.agent is None:
            return None
        return replace(
            self.agent,
            name=edit.name or self.agent.name,
            description=edit.description or self.agent.description,
            rules=edit.rules if edit.rules is not None else self.agent.rules,
        )

    async def delete(self, agent_id):
        self.deleted.append(agent_id)
        return self.agent is not None


def agent_client(queries=None, editor=None):
    return client_for(
        router,
        agent_queries=queries or FakeAgentQueries(),
        agent_editor=editor or FakeEditor(),
        create_agent=FakeCreate(),
        generate_prompt_version=FakeGenerate(),
        activate_prompt_version=FakeActivate(),
        freeze_agent=FakeFreeze(),
    )


async def test_agent_crud_happy_paths() -> None:
    queries = FakeAgentQueries()
    editor = FakeEditor()
    client = agent_client(queries, editor)
    async with client:
        created = await client.post(
            "/agents",
            json={"name": "auditor", "description": "review evidence", "rules": []},
        )
        listed = await client.get("/agents")
        found = await client.get(f"/agents/{AGENT}")
        updated = await client.patch(f"/agents/{AGENT}", json={"name": "reviewer"})
        deleted = await client.delete(f"/agents/{AGENT}")
    assert created.status_code == 201
    assert created.json()["agent_id"] == str(AGENT)
    assert listed.json()["agents"][0]["status"] == "draft"
    assert found.json()["name"] == "auditor"
    assert updated.json()["name"] == "reviewer"
    assert deleted.status_code == 204


async def test_crud_missing_and_empty_patch_errors() -> None:
    queries = FakeAgentQueries()
    queries.agent = None
    editor = FakeEditor()
    editor.agent = None
    client = agent_client(queries, editor)
    async with client:
        missing_get = await client.get(f"/agents/{AGENT}")
        missing_update = await client.patch(f"/agents/{AGENT}", json={"name": "x"})
        missing_delete = await client.delete(f"/agents/{AGENT}")
        empty_patch = await client.patch(f"/agents/{AGENT}", json={})
    assert missing_get.status_code == 404
    assert missing_update.status_code == 404
    assert missing_delete.status_code == 404
    assert empty_patch.status_code == 422
    assert empty_patch.json()["error"]["code"] == "validation_error"


async def test_generate_uses_stored_fields_then_accepts_typed_overrides() -> None:
    queries = FakeAgentQueries()
    generator = FakeGenerate()
    client = client_for(
        router,
        agent_queries=queries,
        generate_prompt_version=generator,
    )
    async with client:
        defaulted = await client.post(f"/agents/{AGENT}/generate", json={})
        overridden = await client.post(
            f"/agents/{AGENT}/generate",
            json={"description": "new description", "rules": ["new rule"]},
        )
        queries.agent = None
        missing = await client.post(f"/agents/{AGENT}/generate", json={})
    assert defaulted.status_code == overridden.status_code == 202
    assert generator.commands[0].spec.description == "review evidence"
    assert generator.commands[1].spec.rules == ("new rule",)
    assert missing.status_code == 404


async def test_activate_freeze_and_progress_paths() -> None:
    queries = FakeAgentQueries()
    activate = FakeActivate()
    freeze = FakeFreeze()
    client = client_for(
        router,
        agent_queries=queries,
        activate_prompt_version=activate,
        freeze_agent=freeze,
    )
    async with client:
        activated = await client.post(
            f"/agents/{AGENT}/activate", json={"prompt_version_id": str(PROMPT)}
        )
        frozen = await client.post(
            f"/agents/{AGENT}/freeze",
            json={"mission_id": str(MISSION), "reason": "security incident"},
        )
        progress = await client.get(f"/agents/{AGENT}/eval-progress")
        queries.progress = None
        missing_progress = await client.get(f"/agents/{AGENT}/eval-progress")
    assert activated.json() == {"activated": True, "failed_gates": [], "replayed": False}
    assert frozen.json()["grant_revoked"] is True
    assert progress.json()["status"] == "running"
    assert missing_progress.status_code == 404


async def test_agent_router_missing_service_is_503() -> None:
    client = client_for(router)
    async with client:
        response = await client.get("/agents")
    assert response.status_code == 503
