"""Rain is translated at one anti-corruption boundary."""

from dataclasses import replace

import pytest

from procuregraph.domain.payment.credential import CredentialState
from procuregraph.infrastructure.rails.rain.mapper import RainMapper
from procuregraph.infrastructure.rails.rain.store import (
    AuthorizationState,
    CardLimit,
    LimitMode,
)

from .test_decision import card, prior


@pytest.mark.parametrize(
    ("state", "rain_status"),
    [
        (CredentialState.ACTIVE, "active"),
        (CredentialState.LOCKED, "locked"),
        (CredentialState.USED, "canceled"),
        (CredentialState.RETIRED, "canceled"),
        (CredentialState.EXPIRED, "canceled"),
    ],
)
def test_card_state_mapping(state: CredentialState, rain_status: str) -> None:
    assert RainMapper().card(replace(card(), state=state))["status"] == rain_status


@pytest.mark.parametrize(
    ("rain_status", "internal"),
    [
        ("notActivated", CredentialState.LOCKED),
        ("active", CredentialState.ACTIVE),
        ("locked", CredentialState.LOCKED),
        ("canceled", CredentialState.RETIRED),
    ],
)
def test_rain_card_state_maps_to_internal_vocabulary(
    rain_status: str, internal: CredentialState
) -> None:
    assert RainMapper().credential_state(rain_status) is internal


def test_card_limit_wire_shape_uses_cents_and_verified_frequencies() -> None:
    mapper = RainMapper()

    per_auth = mapper.card(card())
    all_time = mapper.card(replace(card(), limit=CardLimit(5_000, LimitMode.ALL_TIME)))

    assert per_auth["limit"] == {"amount": 1_200, "frequency": "perAuthorization"}
    assert all_time["limit"] == {"amount": 5_000, "frequency": "allTime"}
    assert per_auth["configuration"] == {"displayName": "purchase"}


@pytest.mark.parametrize(
    ("state", "status"),
    [
        (AuthorizationState.AUTHORIZED, "pending"),
        (AuthorizationState.SETTLED, "completed"),
        (AuthorizationState.REJECTED, "declined"),
        (AuthorizationState.REVERSED, "reversed"),
    ],
)
def test_transaction_mapping_round_trips_status(state: AuthorizationState, status: str) -> None:
    mapper = RainMapper()
    transaction = replace(prior(state), declined_reason=None)

    wire = mapper.transaction(transaction)

    assert wire["status"] == status
    assert mapper.authorization_state(status) is state


def test_unknown_vendor_vocabulary_is_rejected() -> None:
    mapper = RainMapper()
    with pytest.raises(ValueError):
        mapper.credential_state("unknown")
    with pytest.raises(ValueError):
        mapper.authorization_state("unknown")
