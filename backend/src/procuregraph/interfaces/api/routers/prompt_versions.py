"""Prompt-version and evaluation-report REST query routes."""

from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from procuregraph.application.ports.prompt_queries import PromptQueriesPort
from procuregraph.domain.shared.ids import AgentId, PromptVersionId
from procuregraph.interfaces.api.openapi import error_responses
from procuregraph.interfaces.api.routers.dependencies import require_service
from procuregraph.interfaces.api.routers.errors import ApiError, ErrorEnvelopeRoute
from procuregraph.interfaces.api.schemas.errors import ErrorEnvelope
from procuregraph.interfaces.api.schemas.prompt_versions import (
    EvalReportResponse,
    PromptVersionListResponse,
    PromptVersionResponse,
)

router = APIRouter(tags=["prompt-versions"], route_class=ErrorEnvelopeRoute)
ERRORS = error_responses(ErrorEnvelope, 404, 422, 503)


def prompt_queries(request: Request) -> PromptQueriesPort:
    return cast(PromptQueriesPort, require_service(request, "prompt_queries"))


@router.get(
    "/agents/{agent_id}/prompt-versions",
    response_model=PromptVersionListResponse,
    responses=ERRORS,
)
async def list_prompt_versions(
    agent_id: UUID,
    queries: Annotated[PromptQueriesPort, Depends(prompt_queries)],
) -> PromptVersionListResponse:
    versions = await queries.list_versions(AgentId(agent_id))
    return PromptVersionListResponse(
        prompt_versions=tuple(PromptVersionResponse.model_validate(version) for version in versions)
    )


@router.get(
    "/prompt-versions/{prompt_version_id}/eval-report",
    response_model=EvalReportResponse,
    responses=ERRORS,
)
async def get_eval_report(
    prompt_version_id: UUID,
    queries: Annotated[PromptQueriesPort, Depends(prompt_queries)],
) -> EvalReportResponse:
    report = await queries.eval_report(PromptVersionId(prompt_version_id))
    if report is None:
        raise ApiError(404, "eval_report_not_found", "evaluation report was not found")
    return EvalReportResponse.model_validate(report)
