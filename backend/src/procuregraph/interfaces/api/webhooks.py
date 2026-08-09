"""Thin Rain webhook and mock-merchant HTTP routes with injectable ports."""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Protocol

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from procuregraph.application.ports.errors import InvalidWebhookError
from procuregraph.application.ports.rain_webhook_verifier import RainWebhookVerifierPort
from procuregraph.application.ports.webhook_inbox import (
    InboxDisposition,
    WebhookInboxPort,
)


class MockAuthorizationPort(Protocol):
    """Mock-only detailed authorization surface used by the LegacyBatch HTTP route."""

    async def simulate_authorization(self, request: Mapping[str, object]) -> Mapping[str, object]:
        """Return one mapped authorization transaction."""
        ...


class MockAuthorizationBody(BaseModel):
    """LegacyBatch's exact mock merchant authorization request."""

    card_id: str
    merchant_id: str
    merchant_name: str
    mcc: str
    amount_cents: int


def build_rain_webhook_router(
    verifier: RainWebhookVerifierPort, inbox: WebhookInboxPort
) -> APIRouter:
    """Build POST /webhooks/rain without constructing infrastructure."""
    router = APIRouter()

    @router.post("/webhooks/rain")
    async def receive(request: Request) -> JSONResponse:
        raw_body = await request.body()
        try:
            event = await verifier.verify(request.headers, raw_body)
        except InvalidWebhookError:
            return JSONResponse({"error": "invalid Rain webhook"}, status_code=401)
        claim = await inbox.claim(event)
        if claim.disposition is InboxDisposition.ACCEPTED:
            return JSONResponse({"status": "accepted"}, status_code=202)
        if claim.disposition is InboxDisposition.REPROCESS:
            return JSONResponse({"status": "reprocessed"}, status_code=202)
        if claim.disposition is InboxDisposition.DUPLICATE:
            return JSONResponse({"status": "duplicate"}, status_code=200)
        await inbox.record_security_event(
            event.event_id, claim.existing_hash or "", event.payload_hash
        )
        return JSONResponse(
            {"error": "webhook event id was reused with a different payload"},
            status_code=409,
        )

    return router


def build_mock_rain_router(authorizer: MockAuthorizationPort) -> APIRouter:
    """Build the mock-only POST /mock-rain/authorize endpoint."""
    router = APIRouter()

    @router.post("/mock-rain/authorize")
    async def authorize(body: MockAuthorizationBody) -> Mapping[str, object]:
        return await authorizer.simulate_authorization(body.model_dump())

    return router


def include_rain_routes(
    application: FastAPI,
    verifier: RainWebhookVerifierPort,
    inbox: WebhookInboxPort,
    authorizer: MockAuthorizationPort | None = None,
) -> None:
    """Include webhook routes and env-gate the mock-only merchant endpoint."""
    application.include_router(build_rain_webhook_router(verifier, inbox))
    if os.environ.get("MOCK_RAIN_ENABLED") != "1":
        return
    if authorizer is None:
        raise RuntimeError("MOCK_RAIN_ENABLED=1 requires a mock authorization adapter")
    application.include_router(build_mock_rain_router(authorizer))
