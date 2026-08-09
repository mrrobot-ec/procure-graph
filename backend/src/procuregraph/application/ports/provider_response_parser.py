"""Consumer-shaped port for classifying an untrusted provider response."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ProviderResponseContext:
    """Trusted purchase facts kept separate from the untrusted response body."""

    mandate: Mapping[str, object]
    scorer_decision: Mapping[str, object]
    idempotency_key: str
    policy_defaults: Mapping[str, object]
    provider_response: Mapping[str, object]


class ProviderResponseParserPort(Protocol):
    """Return flags only; provider text has no path to a payment proposal."""

    async def parse(self, context: ProviderResponseContext) -> tuple[str, ...]: ...
