"""Live checkout trusts a new Rain transaction, never a simulator acknowledgement."""

from collections import deque

import httpx
import pytest

from procuregraph.application.ports.card_authorization import CardAuthorizationRequest
from procuregraph.application.ports.card_transactions_query import CardAuthStatus
from procuregraph.application.ports.errors import CardRailError
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.rails.rain.live.authorization import (
    LiveRainAuthorizationStrategy,
)
from procuregraph.infrastructure.rails.rain.live.mapper import RainAuthorization


class CardTransactions:
    def __init__(self, pages: tuple[tuple[RainAuthorization, ...], ...]) -> None:
        self.pages = deque(pages)

    async def list_authorizations(self, card_ref: str) -> tuple[RainAuthorization, ...]:
        assert card_ref == "card-1"
        return self.pages.popleft()


def transaction(
    auth_id: str,
    status: CardAuthStatus,
    reason: str | None = None,
) -> RainAuthorization:
    return RainAuthorization(auth_id, "merchant-1", 100, status, reason)


def request(currency: str = "USD") -> CardAuthorizationRequest:
    return CardAuthorizationRequest("card-1", "merchant-1", Money(100, currency), "test:key")


async def test_live_authorization_returns_the_new_rain_decision_after_polling() -> None:
    requests: list[httpx.Request] = []

    def trigger(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(202, json={"status": "accepted"})

    existing = transaction("tx-old", CardAuthStatus.SETTLED)
    declined = transaction("tx-new", CardAuthStatus.DECLINED, "merchant_not_allowed")
    cards = CardTransactions(((existing,), (existing,), (existing, declined)))
    sleeps: list[float] = []

    async def sleep(delay: float) -> None:
        sleeps.append(delay)

    async with httpx.AsyncClient(transport=httpx.MockTransport(trigger)) as client:
        strategy = LiveRainAuthorizationStrategy(
            "https://organizer.test/authorize",
            client,
            cards,  # type: ignore[arg-type]  # narrow transaction-surface fake
            sleep,
        )
        result = await strategy.authorize(request())

    assert result.approved is False
    assert result.auth_id == "tx-new"
    assert result.declined_reason == "merchant_not_allowed"
    assert len(sleeps) == 1
    assert b'"card_id":"card-1"' in requests[0].content


async def test_live_authorization_approves_pending_or_settled_transactions() -> None:
    for status in (CardAuthStatus.PENDING, CardAuthStatus.SETTLED):
        cards = CardTransactions(((), (transaction(f"tx-{status}", status),)))
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _request: httpx.Response(200))
        ) as client:
            result = await LiveRainAuthorizationStrategy(
                "https://organizer.test/authorize",
                client,
                cards,  # type: ignore[arg-type]  # narrow transaction-surface fake
                lambda _delay: _completed_sleep(),
            ).authorize(request())
        assert result.approved is True


async def _completed_sleep() -> None:
    return None


async def test_live_authorization_fails_closed_on_currency_route_or_confirmation() -> None:
    cards = CardTransactions(((), (), (), (), (), ()))
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _request: httpx.Response(503))
    ) as client:
        strategy = LiveRainAuthorizationStrategy(
            "https://organizer.test/authorize",
            client,
            cards,  # type: ignore[arg-type]  # narrow transaction-surface fake
            lambda _delay: _completed_sleep(),
        )
        with pytest.raises(ValueError, match="USD"):
            await strategy.authorize(request("EUR"))
        with pytest.raises(CardRailError, match="route failed"):
            await strategy.authorize(request())

    cards = CardTransactions(((), (), (), (), (), ()))
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _request: httpx.Response(202))
    ) as client:
        strategy = LiveRainAuthorizationStrategy(
            "https://organizer.test/authorize",
            client,
            cards,  # type: ignore[arg-type]  # narrow transaction-surface fake
            lambda _delay: _completed_sleep(),
        )
        with pytest.raises(CardRailError, match="without a new Rain transaction"):
            await strategy.authorize(request())
