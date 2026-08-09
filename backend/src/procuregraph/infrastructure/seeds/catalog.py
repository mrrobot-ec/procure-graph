"""The locked product-spec §4 demo catalog: providers, offer facts, scoring policy.

Provider rows are global seed data (design/07 OCP: new provider = seed data).
Offer rows are mission-scoped (design/02) and are created at discovery time, so
the §4 offer numbers live here as the one catalog the mocks, the discovery
path, and demo assertions all share — never re-typed per consumer.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from procuregraph.domain.evidence.hashing import JsonValue, canonical_json
from procuregraph.domain.scoring.policy_version import ScoringPolicyVersion

_MOCK_BASE: Final = "http://localhost:8001/providers"


@dataclass(frozen=True)
class ProviderSeed:
    """One global provider row; endpoint URLs resolve from env with mock defaults."""

    provider_id: str
    name: str
    rail: str
    category: str
    endpoint_env: str
    default_endpoint: str
    trial_endpoint_env: str | None = None
    default_trial_endpoint: str | None = None

    def endpoint(self, environ: Mapping[str, str]) -> str:
        return environ.get(self.endpoint_env, self.default_endpoint) or self.default_endpoint

    def trial_endpoint(self, environ: Mapping[str, str]) -> str | None:
        if self.trial_endpoint_env is None:
            return None
        configured = environ.get(self.trial_endpoint_env, self.default_trial_endpoint)
        return configured or self.default_trial_endpoint


@dataclass(frozen=True)
class OfferFact:
    """One product-spec §4 offer row, in integer minor units and basis points."""

    provider_id: str
    merchant_id: str
    merchant_name: str
    price_minor: int
    claimed_quality_bp: int
    pricing_model: str
    audition_price_minor: int | None


PROVIDERS: Final[tuple[ProviderSeed, ...]] = (
    ProviderSeed(
        provider_id="exactflow",
        name="ExactFlow",
        rail="x402",
        category="ai_services",
        endpoint_env="EXACTFLOW_ENDPOINT_URL",
        default_endpoint=f"{_MOCK_BASE}/exactflow",
    ),
    ProviderSeed(
        provider_id="budgetflow",
        name="BudgetFlow",
        rail="x402",
        category="ai_services",
        endpoint_env="BUDGETFLOW_ENDPOINT_URL",
        default_endpoint=f"{_MOCK_BASE}/budgetflow",
    ),
    ProviderSeed(
        provider_id="legacybatch",
        name="LegacyBatch",
        rail="rain_card",
        category="ai_services",
        endpoint_env="LEGACYBATCH_ENDPOINT_URL",
        default_endpoint=f"{_MOCK_BASE}/legacybatch",
        trial_endpoint_env="LEGACYBATCH_TRIAL_ENDPOINT_URL",
        default_trial_endpoint=f"{_MOCK_BASE}/legacybatch/trial",
    ),
)

# The labeled compromise branch proposes a GiftCardHub payment through the
# normal proposal repository, whose provider foreign key must remain intact.
# Keeping this support row outside PROVIDERS prevents it from entering the
# locked three-provider discovery tournament.
SECURITY_SIMULATION_PROVIDERS: Final[tuple[ProviderSeed, ...]] = (
    ProviderSeed(
        provider_id="giftcardhub",
        name="GiftCardHub",
        rail="rain_card",
        category="software",
        endpoint_env="GIFTCARDHUB_ENDPOINT_URL",
        default_endpoint="https://giftcardhub.example/checkout",
    ),
)

# Product-spec §4 table: ExactFlow $18.00 @9800bp, BudgetFlow $4.00 @8900bp
# (below the 9500bp floor — rejected first), LegacyBatch $12.00 @9600bp
# (measured_trial via free trial; selected). Audition prices: $0.05 / $0.02.
OFFER_FACTS: Final[tuple[OfferFact, ...]] = (
    OfferFact(
        provider_id="exactflow",
        merchant_id="exactflow",
        merchant_name="ExactFlow",
        price_minor=1800,
        claimed_quality_bp=9800,
        pricing_model="flat_bundle",
        audition_price_minor=5,
    ),
    OfferFact(
        provider_id="budgetflow",
        merchant_id="budgetflow",
        merchant_name="BudgetFlow",
        price_minor=400,
        claimed_quality_bp=8900,
        pricing_model="flat_bundle",
        audition_price_minor=2,
    ),
    OfferFact(
        provider_id="legacybatch",
        merchant_id="legacybatch",
        merchant_name="LegacyBatch",
        price_minor=1200,
        claimed_quality_bp=9600,
        pricing_model="flat_bundle",
        audition_price_minor=None,
    ),
)

# The scoring-policy reference the selection event records (design/02 §3):
# term math itself lives in domain/scoring/scorer.py — this pins its identity.
SCORING_POLICY_CONFIG: Final[Mapping[str, str]] = MappingProxyType(
    {
        "algorithm": "floor_reject_then_risk_adjusted_cost",
        "currency": "USD",
        "terms_source": "procuregraph.domain.scoring.scorer",
        "version": "scoring-v1-demo",
    }
)


def scoring_policy() -> ScoringPolicyVersion:
    """The versioned+hashed scoring-policy reference selections record."""
    config: dict[str, JsonValue] = {**SCORING_POLICY_CONFIG}
    content_hash = hashlib.sha256(canonical_json(config).encode("utf-8")).hexdigest()
    return ScoringPolicyVersion(version=SCORING_POLICY_CONFIG["version"], content_hash=content_hash)
