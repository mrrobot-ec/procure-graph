"""Provider catalog and offer REST query routes."""

from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from procuregraph.application.ports.provider_queries import ProviderQueriesPort
from procuregraph.domain.shared.ids import MissionId, ProviderId
from procuregraph.interfaces.api.openapi import error_responses
from procuregraph.interfaces.api.routers.dependencies import require_service
from procuregraph.interfaces.api.routers.errors import ErrorEnvelopeRoute
from procuregraph.interfaces.api.schemas.errors import ErrorEnvelope
from procuregraph.interfaces.api.schemas.providers import (
    OfferListResponse,
    OfferResponse,
    ProviderListResponse,
    ProviderResponse,
)

router = APIRouter(prefix="/providers", tags=["providers"], route_class=ErrorEnvelopeRoute)
ERRORS = error_responses(ErrorEnvelope, 422, 503)


def provider_queries(request: Request) -> ProviderQueriesPort:
    return cast(ProviderQueriesPort, require_service(request, "provider_queries"))


@router.get("", response_model=ProviderListResponse, responses=ERRORS)
async def list_providers(
    queries: Annotated[ProviderQueriesPort, Depends(provider_queries)],
) -> ProviderListResponse:
    providers = await queries.list_providers()
    return ProviderListResponse(
        providers=tuple(ProviderResponse.model_validate(provider) for provider in providers)
    )


@router.get("/{provider_id}/offers", response_model=OfferListResponse, responses=ERRORS)
async def list_offers(
    provider_id: str,
    mission_id: UUID,
    queries: Annotated[ProviderQueriesPort, Depends(provider_queries)],
) -> OfferListResponse:
    offers = await queries.list_offers(ProviderId(provider_id), MissionId(mission_id))
    return OfferListResponse(offers=tuple(OfferResponse.model_validate(offer) for offer in offers))
