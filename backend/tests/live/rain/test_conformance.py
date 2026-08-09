"""Opt-in proof that Rain itself enforces scoped-card MCC restrictions."""

import os
from typing import ClassVar
from uuid import uuid4

import pytest

from procuregraph.application.ports.card_issuance import IssueCardRequest
from procuregraph.domain.payment.card_scope import CardScope
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.rails.rain.live.factory import build_live_rain
from procuregraph.infrastructure.rails.rain.merchant_adapter import MerchantProfile

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not os.environ.get("RAIN_API_KEY"), reason="RAIN_API_KEY is not set"),
]


class EnvironmentSettings:
    mock_rain_enabled = False
    environ: ClassVar[dict[str, str]] = {**os.environ, "LIVE_RAIN_SANDBOX": "1"}


async def test_scoped_card_automatically_declines_gift_card_mcc() -> None:
    """Fund→issue MCC 7372→approve→auto-decline MCC 5947→settle."""
    profiles = {
        "legacybatch": MerchantProfile("LegacyBatch", "7372"),
        "giftcardhub": MerchantProfile("GiftCardHub", "5947"),
    }
    ports = build_live_rain(EnvironmentSettings(), merchants=profiles)
    contract_id = ports.config.collateral_contract_id
    assert contract_id, "RAIN_COLLATERAL_CONTRACT_ID is required"
    try:
        await ports.simulator.fund_collateral(contract_id, 1_200)
        card = await ports.card_issuance.issue_card(
            IssueCardRequest(
                CardScope("legacybatch", Money(1_200, "USD"), 20),
                "procuregraph-live-enforcement",
                f"rain-live-{uuid4().hex}",
            )
        )
        declined = await ports.simulator.authorize(card.card_ref, profiles["giftcardhub"], 1)
        approved = await ports.simulator.authorize(card.card_ref, profiles["legacybatch"], 1_000)
        assert approved.status == "authorized"
        assert declined.status == "declined"
        assert declined.declined_reason == "blocked_mcc"
        assert "declineReason" not in approved.raw_json
        settled = await ports.simulator.settle(approved.transaction_id, 1_000)
        assert settled.status == "settled"
    finally:
        await ports.aclose()
