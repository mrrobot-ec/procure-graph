from procuregraph.infrastructure.db import offer_converter
from tests.unit.infrastructure.db.conftest import offer


def test_offer_round_trip_through_joined_provider_row() -> None:
    source = offer()
    provider_row, row = offer_converter.from_domain(source)
    row.update(
        category=provider_row["category"],
        provider_rail=provider_row["rail"],
        endpoint_url=provider_row["endpoint_url"],
        trial_endpoint_url=provider_row["trial_endpoint_url"],
    )
    assert offer_converter.to_domain(row) == source


def test_offer_missing_optional_terms_uses_safe_defaults() -> None:
    provider_row, row = offer_converter.from_domain(offer())
    row["terms"] = {}
    row.update(
        category=provider_row["category"],
        provider_rail=provider_row["rail"],
        endpoint_url=provider_row["endpoint_url"],
        trial_endpoint_url=None,
    )
    restored = offer_converter.to_domain(row)
    assert restored.audition_price.amount_minor == 0
    assert not restored.recurring_terms
