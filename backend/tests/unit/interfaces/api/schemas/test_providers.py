"""Provider offer integer-unit constraints."""

from uuid import UUID

import pytest
from pydantic import ValidationError

from procuregraph.interfaces.api.schemas.providers import OfferResponse


def test_offer_quality_is_bounded_basis_points() -> None:
    fields = {
        "id": UUID(int=1),
        "mission_id": UUID(int=2),
        "provider_id": "provider",
        "price_minor": 1,
        "currency": "USD",
        "pricing_model": "per_unit",
        "claimed_quality_bp": 10_001,
        "merchant_id": "merchant",
        "merchant_name": "Merchant",
        "version": 1,
        "expires_at": None,
    }
    with pytest.raises(ValidationError):
        OfferResponse.model_validate(fields)
