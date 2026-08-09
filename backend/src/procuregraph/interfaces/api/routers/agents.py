"""Agent registry REST routes translating HTTP payloads to use-case commands."""

from __future__ import annotations

from typing import cast
from uuid import UUID

from fastapi import APIRouter, Request
from starlette.responses import Response

from procuregraph.application.agents.activate_prompt_version import (
    ActivatePromptVersion,
    ActivatePromptVersionCommand,
)
from procuregraph.application.agents.create_agent import CreateAgent, CreateAgentCommand
from procuregraph.application.agents.freeze_agent import FreezeAgent, FreezeAgentCommand
from procuregraph.application.agents.generate_prompt_version import (
    GeneratePromptVersion,
    GeneratePromptVersionCommand,
)
from procuregraph.application.ports.agent_editor import AgentEdit, AgentEditorPort
from procuregraph.application.ports.agent_queries import AgentQueriesPort, AgentReadModel
from procuregraph.application.ports.prompt_generator import PromptSpec
from procuregraph.domain.shared.ids import AgentId, MissionId, PromptVersionId
from procuregraph.interfaces.api.openapi import error_responses
from procuregraph.interfaces.api.routers.dependencies import require_service
from procuregraph.interfaces.api.routers.errors import ApiError, ErrorEnvelopeRoute
from procuregraph.interfaces.api.schemas.agents import (
    AgentActivateRequest,
    AgentActivationResponse,
    AgentCreatedResponse,
    AgentCreateRequest,
    AgentFreezeRequest,
    AgentFreezeResponse,
    AgentGenerateRequest,
    AgentListResponse,
    AgentResponse,
    AgentUpdateRequest,
    EvaluationProgressResponse,
    PromptGenerationResponse,
)
from procuregraph.interfaces.api.schemas.errors import ErrorEnvelope

router = APIRouter(prefix="/agents", tags=["agents"], route_class=ErrorEnvelopeRoute)
ERRORS = error_responses(ErrorEnvelope, 404, 409, 422, 503)


def _service(request: Request, name: str) -> object:
    return require_service(request, name)


@router.post("", response_model=AgentCreatedResponse, status_code=201, responses=ERRORS)
async def create_agent(body: AgentCreateRequest, request: Request) -> AgentCreatedResponse:
    use_case = cast(CreateAgent, _service(request, "create_agent"))
    result = await use_case.execute(CreateAgentCommand(body.name, body.description, body.rules))
    return AgentCreatedResponse(agent_id=result.agent_id, replayed=result.replayed)


@router.get("", response_model=AgentListResponse, responses=ERRORS)
async def list_agents(request: Request) -> AgentListResponse:
    queries = cast(AgentQueriesPort, _service(request, "agent_queries"))
    agents = await queries.list_agents()
    return AgentListResponse(agents=tuple(_agent_response(agent) for agent in agents))


@router.get("/{agent_id}", response_model=AgentResponse, responses=ERRORS)
async def get_agent(agent_id: UUID, request: Request) -> AgentResponse:
    queries = cast(AgentQueriesPort, _service(request, "agent_queries"))
    agent = await queries.get(AgentId(agent_id))
    if agent is None:
        raise ApiError(404, "agent_not_found", "agent was not found")
    return _agent_response(agent)


@router.patch("/{agent_id}", response_model=AgentResponse, responses=ERRORS)
async def update_agent(agent_id: UUID, body: AgentUpdateRequest, request: Request) -> AgentResponse:
    editor = cast(AgentEditorPort, _service(request, "agent_editor"))
    agent = await editor.update(
        AgentId(agent_id), AgentEdit(body.name, body.description, body.rules)
    )
    if agent is None:
        raise ApiError(404, "agent_not_found", "agent was not found")
    return _agent_response(agent)


@router.delete("/{agent_id}", status_code=204, response_model=None, responses=ERRORS)
async def delete_agent(agent_id: UUID, request: Request) -> Response:
    editor = cast(AgentEditorPort, _service(request, "agent_editor"))
    if not await editor.delete(AgentId(agent_id)):
        raise ApiError(404, "agent_not_found", "agent was not found")
    return Response(status_code=204)


@router.post(
    "/{agent_id}/generate",
    response_model=PromptGenerationResponse,
    status_code=202,
    responses=ERRORS,
)
async def generate_prompt(
    agent_id: UUID, body: AgentGenerateRequest, request: Request
) -> PromptGenerationResponse:
    queries = cast(AgentQueriesPort, _service(request, "agent_queries"))
    agent = await queries.get(AgentId(agent_id))
    if agent is None:
        raise ApiError(404, "agent_not_found", "agent was not found")
    spec = PromptSpec(
        agent.name,
        body.description if body.description is not None else agent.description,
        body.rules if body.rules is not None else agent.rules,
    )
    use_case = cast(GeneratePromptVersion, _service(request, "generate_prompt_version"))
    result = await use_case.execute(GeneratePromptVersionCommand(AgentId(agent_id), spec))
    return PromptGenerationResponse(
        prompt_version_id=result.prompt_version_id,
        version=result.version,
        boilerplate_hash=result.boilerplate_hash,
    )


@router.post("/{agent_id}/activate", response_model=AgentActivationResponse, responses=ERRORS)
async def activate_agent(
    agent_id: UUID, body: AgentActivateRequest, request: Request
) -> AgentActivationResponse:
    use_case = cast(ActivatePromptVersion, _service(request, "activate_prompt_version"))
    result = await use_case.execute(
        ActivatePromptVersionCommand(AgentId(agent_id), PromptVersionId(body.prompt_version_id))
    )
    return AgentActivationResponse(
        activated=result.activated,
        failed_gates=result.failed_gates,
        replayed=result.replayed,
    )


@router.post("/{agent_id}/freeze", response_model=AgentFreezeResponse, responses=ERRORS)
async def freeze_agent(
    agent_id: UUID, body: AgentFreezeRequest, request: Request
) -> AgentFreezeResponse:
    use_case = cast(FreezeAgent, _service(request, "freeze_agent"))
    result = await use_case.execute(
        FreezeAgentCommand(AgentId(agent_id), MissionId(body.mission_id), body.reason)
    )
    return AgentFreezeResponse(
        frozen=result.frozen,
        grant_revoked=result.grant_revoked,
        replayed=result.replayed,
    )


@router.get(
    "/{agent_id}/eval-progress", response_model=EvaluationProgressResponse, responses=ERRORS
)
async def evaluation_progress(agent_id: UUID, request: Request) -> EvaluationProgressResponse:
    queries = cast(AgentQueriesPort, _service(request, "agent_queries"))
    progress = await queries.evaluation_progress(AgentId(agent_id))
    if progress is None:
        raise ApiError(404, "evaluation_not_found", "evaluation progress was not found")
    return EvaluationProgressResponse.model_validate(progress)


def _agent_response(agent: AgentReadModel) -> AgentResponse:
    return AgentResponse.model_validate(agent)
