"""Deterministic Rain mock fixtures."""

from datetime import UTC, datetime, timedelta

import pytest

from procuregraph.infrastructure.rails.rain.ids import SeededIdGenerator
from procuregraph.infrastructure.rails.rain.mock_issuer import (
    IssueCardCommand,
    MockRainCardIssuer,
)
from procuregraph.infrastructure.rails.rain.store import (
    CardLimit,
    LimitMode,
    MerchantScope,
    MockRainStore,
)
from procuregraph.infrastructure.rails.rain.webhook import MockRainWebhook

NOW = datetime(2026, 8, 8, 17, 21, 3, tzinfo=UTC)
SECRET = "mock-rain-test-secret"  # noqa: S105  # non-credential test-only HMAC input


class FakeClock:
    def __init__(self, now: datetime = NOW) -> None:
        self.current = now

    def now(self) -> datetime:
        return self.current


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def store() -> MockRainStore:
    return MockRainStore()


@pytest.fixture
def issuer(clock: FakeClock, store: MockRainStore) -> MockRainCardIssuer:
    ids = SeededIdGenerator("mission-42")
    webhook = MockRainWebhook(SECRET, clock, ids)
    return MockRainCardIssuer(store, webhook, ids, clock)


@pytest.fixture
def issue_command() -> IssueCardCommand:
    return IssueCardCommand(
        user_id="user-1",
        limit=CardLimit(1_200, LimitMode.PER_AUTHORIZATION),
        scope=MerchantScope(
            merchant_id="mock-legacybatch",
            merchant_name="LegacyBatch Inc",
            allowed_mccs=("5734",),
            single_use=True,
            expires_at=NOW + timedelta(minutes=20),
        ),
        display_name="purchase-proposal-1",
        idempotency_key="issue-proposal-1",
    )
