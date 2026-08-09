"""ProviderDocNormalizerPort: discover_providers' need to normalize provider docs."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from procuregraph.domain.payment.rail import Rail


@dataclass(frozen=True)
class TrustedProviderFacts:
    """Catalog-owned spend coordinates and prices that an LLM cannot override."""

    merchant_id: str
    merchant_name: str
    category: str
    rail: Rail
    endpoint_url: str
    trial_endpoint_url: str | None
    price_minor: int
    audition_price_minor: int


@dataclass(frozen=True)
class ProviderMoneyNormalization:
    """One LLM money value replaced by its trusted catalog value."""

    field: str
    observed_minor: int | None
    trusted_minor: int


@dataclass(frozen=True)
class ProviderIdentityMismatch:
    """One scout identity coordinate that disagrees with the trusted catalog."""

    field: str
    observed: str | None
    trusted: str | None


@dataclass(frozen=True)
class ProviderIdentityRejection:
    """A known provider id paired with foreign spend coordinates; never an offer."""

    provider_id: str
    mismatches: tuple[ProviderIdentityMismatch, ...]


@dataclass(frozen=True)
class ProviderCandidate:
    """A normalized provider offer candidate extracted from provider documentation."""

    provider_id: str
    merchant_id: str
    merchant_name: str
    category: str
    rail: Rail
    price_minor: int
    audition_price_minor: int
    claimed_quality_bp: int
    endpoint_url: str
    trial_endpoint_url: str | None = None
    recurring_terms: bool = False
    money_normalizations: tuple[ProviderMoneyNormalization, ...] = ()


type ProviderNormalization = ProviderCandidate | ProviderIdentityRejection


class ProviderDocNormalizerPort(Protocol):
    """Normalizes raw provider docs into typed candidates for offer creation."""

    async def normalize(self, docs: Sequence[str]) -> tuple[ProviderNormalization, ...]:
        """Extract catalog-bound candidates and explicit identity rejections."""
        ...
