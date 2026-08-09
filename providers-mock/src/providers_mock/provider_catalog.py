"""Mock provider parameters — product-spec provider table + build-plan Task 3.1.

Conventions: money = int minor units (USDC atomic units for x402 offers, cents
for the Rain-card checkout), quality = int basis points, slugs = lowercase.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderSpec:
    """One mock provider's seeded behavior parameters."""

    slug: str
    display_name: str
    quality_bp: int
    latency_ms: int
    seed: str


EXACTFLOW = ProviderSpec(
    slug="exactflow", display_name="ExactFlow", quality_bp=9800, latency_ms=430, seed="exactflow-v9"
)
# Seeds are chosen so the accuracy the BUYER grades on its 100-item hidden set
# lands exactly on the product-spec §4 table: ExactFlow 98/100 (9800 bp),
# BudgetFlow 89/100 (8900 bp — below the 9500 bp floor, rejected first),
# LegacyBatch 96/100 (9600 bp) and 241/250 (9640 bp) on the disjoint holdout.
# A seed is a mock's error PATTERN, not an answer key: nothing here says which
# ticket is which, only which draws come out below the quality knob.
BUDGETFLOW = ProviderSpec(
    slug="budgetflow",
    display_name="BudgetFlow",
    quality_bp=8900,
    latency_ms=210,
    seed="budgetflow-v2",
)
# Trial latency is a mock parameter (batch-oriented provider, slower than the
# x402 providers); the product spec fixes only its quality (9600 bp).
LEGACYBATCH = ProviderSpec(
    slug="legacybatch",
    display_name="LegacyBatch",
    quality_bp=9600,
    latency_ms=800,
    seed="legacybatch-v16",
)

# x402 audition prices in USDC atomic units (6 decimals): the benchmark price
# for a 20-ticket sample per product spec beat 3 ($0.05 / $0.02). The per-ticket
# production rates ($18.00 and $4.00 per 1000 tickets) are provider offer data
# seeded in the backend, not part of this wire contract.
EXACTFLOW_AUDITION_PRICE_ATOMIC = 50_000
BUDGETFLOW_AUDITION_PRICE_ATOMIC = 20_000

# LegacyBatch checkout: flat $12.00 charged via the Rain scoped card, in cents.
LEGACYBATCH_CHECKOUT_AMOUNT_CENTS = 1_200
