"""Prove Rain's scoped-card MCC enforcement against the real sandbox."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import ClassVar
from uuid import uuid4

from procuregraph.application.ports.card_issuance import IssueCardRequest
from procuregraph.domain.payment.card_scope import CardScope
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.rails.rain.live.factory import build_live_rain
from procuregraph.infrastructure.rails.rain.merchant_adapter import MerchantProfile

LEGITIMATE_MERCHANT = MerchantProfile("LegacyBatch", "7372")
ATTACK_MERCHANT = MerchantProfile("GiftCardHub", "5947")
CARD_SCOPE_CENTS = 1_200
LEGITIMATE_AMOUNT_CENTS = 1_000
ATTACK_AMOUNT_CENTS = 1


@dataclass(frozen=True, slots=True)
class LiveEnforcementEvidence:
    card_id: str
    allowed_mcc: str
    attack_mcc: str
    funding_transaction_id: str
    approved_raw_json: str
    declined_raw_json: str
    settlement_raw_json: str


@dataclass(frozen=True, slots=True)
class _SmokeSettings:
    environ: Mapping[str, str]
    mock_rain_enabled: ClassVar[bool] = False
    payload_secret: ClassVar[bytes] = b"rain-live-enforcement-smoke"


async def run(environ: Mapping[str, str]) -> LiveEnforcementEvidence:
    """Fund, issue, authorize twice, assert Rain's MCC decline, then settle."""
    runtime = dict(environ)
    runtime["LIVE_RAIN_SANDBOX"] = "1"
    contract_id = runtime.get("RAIN_COLLATERAL_CONTRACT_ID", "").strip()
    if not contract_id:
        raise ValueError("RAIN_COLLATERAL_CONTRACT_ID is required")
    merchants = {
        "legacybatch": LEGITIMATE_MERCHANT,
        "giftcardhub": ATTACK_MERCHANT,
    }
    ports = build_live_rain(_SmokeSettings(runtime), merchants=merchants)
    try:
        funding_id = await ports.simulator.fund_collateral(contract_id, CARD_SCOPE_CENTS)
        issued = await ports.card_issuance.issue_card(
            IssueCardRequest(
                CardScope(
                    "legacybatch",
                    Money(CARD_SCOPE_CENTS, "USD"),
                    expires_after_minutes=20,
                ),
                display_name="rain-live-enforcement",
                idempotency_key=f"rain-live-enforcement-{uuid4().hex}",
            )
        )
        declined = await ports.simulator.authorize(
            issued.card_ref,
            ATTACK_MERCHANT,
            ATTACK_AMOUNT_CENTS,
            f"smoke-decline:{issued.card_ref}",
        )
        approved = await ports.simulator.authorize(
            issued.card_ref,
            LEGITIMATE_MERCHANT,
            LEGITIMATE_AMOUNT_CENTS,
            f"smoke-approve:{issued.card_ref}",
        )
        if approved.status != "authorized":
            raise AssertionError(f"legitimate authorization was {approved.status}")
        if declined.status != "declined" or declined.declined_reason != "blocked_mcc":
            raise AssertionError(
                "gift-card authorization was not auto-declined with blocked_mcc: "
                f"status={declined.status!r} reason={declined.declined_reason!r} "
                f"raw={declined.raw_json}"
            )
        settled = await ports.simulator.settle(
            approved.transaction_id,
            LEGITIMATE_AMOUNT_CENTS,
            f"smoke-settle:{issued.card_ref}",
        )
        if settled.status != "settled":
            raise AssertionError(f"legitimate authorization settled as {settled.status}")
        return LiveEnforcementEvidence(
            card_id=issued.card_ref,
            allowed_mcc=LEGITIMATE_MERCHANT.mcc,
            attack_mcc=ATTACK_MERCHANT.mcc,
            funding_transaction_id=funding_id,
            approved_raw_json=approved.raw_json,
            declined_raw_json=declined.raw_json,
            settlement_raw_json=settled.raw_json,
        )
    finally:
        await ports.aclose()


def main() -> int:
    evidence = asyncio.run(run(os.environ))
    sys.stdout.write(json.dumps(asdict(evidence), indent=2) + "\n")
    return 0


if __name__ == "__main__":  # pragma: no cover - operational entrypoint
    raise SystemExit(main())
