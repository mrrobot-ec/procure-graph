"""Paged ledger and demo-verification REST query routes."""

from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from procuregraph.application.ports.ledger_queries import LedgerQueriesPort
from procuregraph.domain.shared.ids import MissionId
from procuregraph.interfaces.api.openapi import error_responses
from procuregraph.interfaces.api.routers.dependencies import require_service
from procuregraph.interfaces.api.routers.errors import ApiError, ErrorEnvelopeRoute
from procuregraph.interfaces.api.schemas.errors import ErrorEnvelope
from procuregraph.interfaces.api.schemas.ledger import (
    LedgerEventPageResponse,
    LedgerEventResponse,
    LedgerSummaryResponse,
)

router = APIRouter(prefix="/ledger", tags=["ledger"], route_class=ErrorEnvelopeRoute)
ERRORS = error_responses(ErrorEnvelope, 404, 422, 503)


def ledger_queries(request: Request) -> LedgerQueriesPort:
    return cast(LedgerQueriesPort, require_service(request, "ledger_queries"))


@router.get(
    "/missions/{mission_id}/events", response_model=LedgerEventPageResponse, responses=ERRORS
)
async def list_events(
    mission_id: UUID,
    queries: Annotated[LedgerQueriesPort, Depends(ledger_queries)],
    after_seq: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> LedgerEventPageResponse:
    page = await queries.events(MissionId(mission_id), after_seq, limit)
    events = tuple(LedgerEventResponse.model_validate(event) for event in page.events)
    return LedgerEventPageResponse(events=events, next_seq=page.next_seq)


@router.get(
    "/missions/{mission_id}/summary", response_model=LedgerSummaryResponse, responses=ERRORS
)
async def ledger_summary(
    mission_id: UUID,
    queries: Annotated[LedgerQueriesPort, Depends(ledger_queries)],
) -> LedgerSummaryResponse:
    summary = await queries.summary(MissionId(mission_id))
    if summary is None:
        raise ApiError(404, "ledger_not_found", "mission ledger was not found")
    return LedgerSummaryResponse.model_validate(summary)
