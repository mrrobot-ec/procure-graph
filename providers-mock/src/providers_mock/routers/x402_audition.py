"""Router factory for x402-paid audition endpoints (used by ExactFlow and BudgetFlow).

The buyer POSTs unlabeled tickets and, after paying over x402, receives the
provider's labels — the paid production endpoint the blind-audition protocol
measures (evidence class measured_production is assigned by the backend, not
claimed here). A new x402 provider is catalog data plus one more factory call
in the composition root, never a modified router body.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from providers_mock.classification import classify
from providers_mock.provider_catalog import ProviderSpec
from providers_mock.tickets import Ticket
from providers_mock.x402_gate import X402PaymentGate


class AuditionItem(BaseModel):
    """One unlabeled ticket submitted for processing."""

    id: str
    text: str


class AuditionRequest(BaseModel):
    """The audition request body: the tickets to label.

    At least one ticket is required — a provider that answers an empty batch is
    not processing anything, and the buyer would grade that silence as a score.
    """

    items: list[AuditionItem] = Field(min_length=1)


def build_x402_audition_router(
    spec: ProviderSpec,
    gate: X402PaymentGate,
    latency_scale: float,
) -> APIRouter:
    """Build the paid audition router for one x402 provider."""
    router = APIRouter()

    @router.post("/audition")
    async def audition(body: AuditionRequest, request: Request) -> Response:
        async def job() -> Mapping[str, object]:
            await asyncio.sleep(spec.latency_ms * latency_scale / 1000)
            results = classify(spec, [Ticket(id=i.id, text=i.text) for i in body.items])
            return {
                "provider": spec.slug,
                "latency_ms": spec.latency_ms,
                "results": [{"ticket_id": r.ticket_id, "label": r.label} for r in results],
            }

        return await gate.process(request, job)

    return router
