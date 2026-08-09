"""Confirmed sandbox authorization route backed by Rain transaction reads."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import httpx

from procuregraph.application.ports.card_authorization import (
    CardAuthorizationRequest,
    CardAuthorizationResult,
)
from procuregraph.application.ports.errors import CardRailError
from procuregraph.infrastructure.rails.rain.live.card_adapter import LiveRainCardAdapter
from procuregraph.infrastructure.rails.rain.live.mapper import RainAuthorization

_QUERY_ATTEMPTS = 5
_QUERY_INTERVAL_SECONDS = 0.1


@dataclass(frozen=True, slots=True)
class LiveRainAuthorizationStrategy:
    """Trigger the organizer procedure, then trust only Rain's transaction record.

    The public issuing API exposes transaction reads but not a card-network charge
    operation. Live composition therefore requires the organizer-provided sandbox
    authorization route. Its response is only a trigger acknowledgement: the
    decision returned to the application is the new transaction observed from Rain.
    """

    authorization_url: str
    http: httpx.AsyncClient
    cards: LiveRainCardAdapter
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep

    async def authorize(self, request: CardAuthorizationRequest) -> CardAuthorizationResult:
        card_ref = request.card_ref
        merchant_id = request.merchant_id
        amount = request.amount
        if amount.currency != "USD":
            raise ValueError("Rain live authorizations require USD")
        before = {record.auth_id for record in await self.cards.list_authorizations(card_ref)}
        await self._trigger(card_ref, merchant_id, amount.amount_minor)
        record = await self._new_transaction(card_ref, before)
        return CardAuthorizationResult(
            approved=record.status.value in {"pending", "settled"},
            auth_id=record.auth_id,
            declined_reason=record.declined_reason,
        )

    async def _trigger(self, card_ref: str, merchant_id: str, amount_minor: int) -> None:
        try:
            response = await self.http.post(
                self.authorization_url,
                json={
                    "card_id": card_ref,
                    "merchant_id": merchant_id,
                    "amount_minor": amount_minor,
                },
            )
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise CardRailError("Rain sandbox authorization route failed") from error

    async def _new_transaction(self, card_ref: str, before: set[str]) -> RainAuthorization:
        for attempt in range(_QUERY_ATTEMPTS):
            records = await self.cards.list_authorizations(card_ref)
            created = tuple(record for record in records if record.auth_id not in before)
            if created:
                return created[-1]
            if attempt + 1 < _QUERY_ATTEMPTS:
                await self.sleep(_QUERY_INTERVAL_SECONDS)
        raise CardRailError(
            "Rain sandbox authorization route returned without a new Rain transaction"
        )


__all__ = ["LiveRainAuthorizationStrategy"]
