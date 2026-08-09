"""Catalog pins: the product-spec provider table stays locked in code."""

from providers_mock.provider_catalog import (
    BUDGETFLOW,
    BUDGETFLOW_AUDITION_PRICE_ATOMIC,
    EXACTFLOW,
    EXACTFLOW_AUDITION_PRICE_ATOMIC,
    LEGACYBATCH,
    LEGACYBATCH_CHECKOUT_AMOUNT_CENTS,
)


def test_quality_and_latency_match_product_spec():
    assert (EXACTFLOW.quality_bp, EXACTFLOW.latency_ms) == (9800, 430)
    assert (BUDGETFLOW.quality_bp, BUDGETFLOW.latency_ms) == (8900, 210)
    assert LEGACYBATCH.quality_bp == 9600


def test_prices_are_int_minor_units():
    assert EXACTFLOW_AUDITION_PRICE_ATOMIC == 50_000  # $0.05 in USDC atomic units
    assert BUDGETFLOW_AUDITION_PRICE_ATOMIC == 20_000  # $0.02
    assert LEGACYBATCH_CHECKOUT_AMOUNT_CENTS == 1_200  # $12.00 in cents


def test_slugs_are_lowercase():
    for spec in (EXACTFLOW, BUDGETFLOW, LEGACYBATCH):
        assert spec.slug == spec.slug.lower()
