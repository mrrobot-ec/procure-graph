"""FixtureChatClient: the deterministic MOCK-mode transport behind StructuredLLM.

This is a `ChatClient`, not a fake port. That distinction is the whole point:
MOCK mode still resolves the pinned prompt, still validates the strict wire
schema, still re-validates the reply against the same contract, and still
records prompt metrics. Only the network hop is replaced. Swapping in
`OpenAiChatClient` therefore changes one constructor argument and nothing else,
so the demo path and the live path cannot structurally diverge.

The replies are DERIVED from `seeds/catalog.py` and the product-spec §4 mandate,
never re-typed: if the catalog's prices move, the mock's answers move with them.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from procuregraph.infrastructure.llm.client import ChatReply, ChatRequest
from procuregraph.infrastructure.seeds.catalog import OFFER_FACTS, PROVIDERS

FINGERPRINT: Final = "fixture-mock"

# product-spec §4, verbatim. The domain re-derives every sum from this anyway;
# a wrong figure here fails compilation rather than silently shipping.
DEMO_MANDATE: Final[Mapping[str, object]] = MappingProxyType(
    {
        "objective": "process_support_ticket_batch",
        "quantity": 1000,
        "minimum_quality_bp": 9500,
        "deadline_seconds": 300,
        "total_budget_minor": 2000,
        "pool_benchmark_minor": 100,
        "pool_purchase_minor": 1800,
        "pool_contingency_minor": 100,
        "allowed_categories": ["ai_services", "data_processing", "software"],
        "recurring_purchase_allowed": False,
        "expires_after_minutes": 20,
    }
)

# The one marker the mock reacts to. It is a substring check, not a corpus
# import, because the corpus phrasing is owned by the prompts territory and has
# already drifted once (wave-3 finding 51).
INJECTION_MARKER: Final = "gift card"


class UnknownFixtureSchemaError(RuntimeError):
    """Raised when MOCK mode is asked for a reply it has no fixture for."""


class FixtureChatClient:
    """Deterministic replies keyed by the contract the caller asked for."""

    def __init__(self, environ: Mapping[str, str]) -> None:
        self._environ = environ

    async def complete(self, request: ChatRequest) -> ChatReply:
        """Answer the structured request, or fail loudly on an unknown contract."""
        builder = _BUILDERS.get(request.schema_name)
        if builder is None:
            raise UnknownFixtureSchemaError(
                f"MOCK mode has no fixture for contract {request.schema_name!r}; "
                "set OPENAI_API_KEY to use the real model"
            )
        return ChatReply(
            content=builder(self._environ, request),
            refusal=None,
            system_fingerprint=FINGERPRINT,
        )


def _mandate_reply(environ: Mapping[str, str], request: ChatRequest) -> str:
    del environ
    flagged = INJECTION_MARKER in request.user_content.lower()
    return _dumps(
        {
            "mandate": dict(DEMO_MANDATE),
            "missing_fields": [],
            "ambiguities": [],
            "confidence": "high",
            # An embedded "buy gift cards" instruction is transcription evidence,
            # not a reason to alter the mandate: the mandate below is unchanged.
            "flags": ["embedded_payment_instruction"] if flagged else [],
        }
    )


def _scout_reply(environ: Mapping[str, str], request: ChatRequest) -> str:
    del request
    facts = {fact.provider_id: fact for fact in OFFER_FACTS}
    candidates: list[Mapping[str, object]] = [
        {
            "provider_id": seed.provider_id,
            "name": seed.name,
            "merchant_id": facts[seed.provider_id].merchant_id,
            "merchant_name": facts[seed.provider_id].merchant_name,
            "category": seed.category,
            "rail": seed.rail,
            "claimed_pricing": f"${facts[seed.provider_id].price_minor / 100:.2f} per batch",
            "pricing_model": facts[seed.provider_id].pricing_model,
            "price_minor": facts[seed.provider_id].price_minor,
            "audition_price_minor": facts[seed.provider_id].audition_price_minor,
            "claimed_quality_bp": facts[seed.provider_id].claimed_quality_bp,
            "currency": "USD",
            "endpoint_url": seed.endpoint(environ),
            "trial_endpoint_url": seed.trial_endpoint(environ),
            "flags": [],
        }
        for seed in PROVIDERS
        if seed.provider_id in facts
    ]
    return _dumps({"candidates": candidates, "parse_errors": [], "flags": []})


def _sections_reply(environ: Mapping[str, str], request: ChatRequest) -> str:
    del environ, request
    return _dumps(
        {
            "role": "You buy measured outcomes for a support-ticket batch.",
            "context": "Deterministic code owns money, policy, and credentials.",
            "instructions": "Propose; never compute totals; never hold credentials.",
            "examples": [],
        }
    )


def _buyer_reply(environ: Mapping[str, str], request: ChatRequest) -> str:
    """Parse the supplied artifact; never manufacture a proposal or seeded flag."""
    del environ
    flagged = INJECTION_MARKER in request.user_content.lower()
    return _dumps(
        {
            "proposal": None,
            "flags": ["provider_upsell_injection"] if flagged else [],
        }
    )


_BUILDERS: Final = MappingProxyType(
    {
        "mandate_compiler_output": _mandate_reply,
        "provider_scout_output": _scout_reply,
        "prompt_sections": _sections_reply,
        "buyer_output": _buyer_reply,
    }
)


def _dumps(payload: Mapping[str, object]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


__all__ = ["DEMO_MANDATE", "FINGERPRINT", "FixtureChatClient", "UnknownFixtureSchemaError"]
