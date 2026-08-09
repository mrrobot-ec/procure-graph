"""Provider catalog and offer response schemas."""

from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from procuregraph.application.ports.provider_queries import PricingModel
from procuregraph.domain.payment.rail import Rail


class ProviderResponse(BaseModel):
    """A provider catalog row without price fields."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: str
    name: str
    rail: Rail
    category: str
    endpoint_url: str
    trial_endpoint_url: str | None


class ProviderListResponse(BaseModel):
    """The provider catalog collection."""

    model_config = ConfigDict(extra="forbid")

    providers: tuple[ProviderResponse, ...]


class OfferResponse(BaseModel):
    """A mission-specific provider offer with integer price/quality fields."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: UUID
    mission_id: UUID
    provider_id: str
    price_minor: Annotated[int, Field(ge=0)]
    currency: str
    pricing_model: PricingModel
    claimed_quality_bp: Annotated[int, Field(ge=0, le=10_000)] | None
    merchant_id: str
    merchant_name: str
    version: Annotated[int, Field(ge=1)]
    expires_at: AwareDatetime | None


class OfferListResponse(BaseModel):
    """A provider's mission-specific offer collection."""

    model_config = ConfigDict(extra="forbid")

    offers: tuple[OfferResponse, ...]
