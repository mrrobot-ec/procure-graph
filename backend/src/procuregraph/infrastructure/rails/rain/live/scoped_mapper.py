"""Scoped-card Rain sandbox mappings and nested spend normalization."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

from procuregraph.application.ports.card_issuance import IssueCardRequest
from procuregraph.infrastructure.rails.rain.live.config import RainLiveConfig
from procuregraph.infrastructure.rails.rain.live.errors import RainProtocolError
from procuregraph.infrastructure.rails.rain.live.mapping_support import (
    items,
    optional_string,
    validated_mcc,
)
from procuregraph.infrastructure.rails.rain.live.mapping_types import RainHttpRequest
from procuregraph.infrastructure.rails.rain.merchant_adapter import MerchantProfile


def issue(
    config: RainLiveConfig,
    merchants: Mapping[str, MerchantProfile],
    now: Callable[[], datetime],
    request: IssueCardRequest,
    sessionid: str | None,
) -> RainHttpRequest:
    if request.scope.limit.currency != "USD":
        raise ValueError("Rain cards require USD")
    if not sessionid:
        raise RainProtocolError("Rain scoped-card issuance requires a sessionid")
    merchant = profile(merchants, request.scope.merchant_lock)
    expires_at = now() + timedelta(minutes=request.scope.expires_after_minutes)
    if expires_at.utcoffset() is None:
        raise RainProtocolError("Rain scoped-card expiry clock must be timezone-aware")
    return RainHttpRequest(
        "POST",
        f"/issuing/users/{quote(config.user_id, safe='')}/cards/scoped",
        payload={
            "amountInUSDCents": request.scope.limit.amount_minor,
            "allowedMccs": [validated_mcc(merchant.mcc)],
            "expiresAt": expires_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        },
        headers={config.idempotency_header: request.idempotency_key, "sessionid": sessionid},
    )


def card(card_ref: str) -> RainHttpRequest:
    return RainHttpRequest("GET", f"/issuing/cards/{quote(card_ref, safe='')}")


def transactions(card_ref: str) -> RainHttpRequest:
    return RainHttpRequest("GET", "/issuing/transactions", query={"cardId": card_ref, "limit": 20})


def spend_items(
    response: object,
) -> tuple[tuple[dict[str, object], dict[str, object]], ...]:
    spends: list[tuple[dict[str, object], dict[str, object]]] = []
    for transaction in items(response, "transactions"):
        if transaction.get("type") != "spend":
            continue
        spend = transaction.get("spend")
        if not isinstance(spend, dict):
            raise RainProtocolError("Rain spend transaction must contain a spend object")
        spends.append((transaction, {str(key): value for key, value in spend.items()}))
    return tuple(spends)


def merchant_id(spend: dict[str, object], merchants: Mapping[str, MerchantProfile]) -> str:
    name = optional_string(spend, "merchantName").strip()
    mcc = optional_string(spend, "merchantCategoryCode").strip()
    for merchant_key, merchant in merchants.items():
        named = name == merchant.name or name.startswith(f"{merchant.name} [procuregraph:")
        if named and merchant.mcc == mcc:
            return merchant_key
    return optional_string(spend, "merchantId")


def profile(merchants: Mapping[str, MerchantProfile], merchant_id: str) -> MerchantProfile:
    try:
        return merchants[merchant_id]
    except KeyError as error:
        raise RainProtocolError(f"Rain merchant profile is missing: {merchant_id}") from error
