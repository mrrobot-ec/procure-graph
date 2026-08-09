"""Legacy Rain issuing endpoint mappings."""

from __future__ import annotations

from urllib.parse import quote

from procuregraph.application.ports.card_issuance import IssueCardRequest
from procuregraph.application.ports.card_transactions_query import CardAuthStatus
from procuregraph.infrastructure.rails.rain.live.config import RainLiveConfig
from procuregraph.infrastructure.rails.rain.live.mapping_support import (
    display_name,
    object_body,
    required_int,
)
from procuregraph.infrastructure.rails.rain.live.mapping_types import (
    RainBalance,
    RainHttpRequest,
)


def issue(config: RainLiveConfig, request: IssueCardRequest) -> RainHttpRequest:
    if request.scope.limit.currency != "USD":
        raise ValueError("Rain cards require USD")
    configuration: dict[str, object] = {
        "displayName": display_name(request.display_name, request.idempotency_key)
    }
    if config.product_id:
        configuration["productId"] = config.product_id
    if config.product_ref:
        configuration["productRef"] = config.product_ref
    controls = {
        "merchantIds": [request.scope.merchant_lock],
        "singleUse": request.scope.single_use,
        "expiresAfterMinutes": request.scope.expires_after_minutes,
        "recurringAllowed": request.scope.recurring_allowed,
    }
    return RainHttpRequest(
        "POST",
        f"/users/{quote(config.user_id, safe='')}/cards",
        payload={
            "type": "virtual",
            "limit": {
                "amount": request.scope.limit.amount_minor,
                "frequency": "perAuthorization",
            },
            "configuration": configuration,
            "spendingControls": controls,
        },
        headers={config.idempotency_header: request.idempotency_key},
    )


def find_issue(config: RainLiveConfig) -> RainHttpRequest:
    return RainHttpRequest("GET", "/cards", query={"userId": config.user_id, "limit": 100})


def card(card_ref: str) -> RainHttpRequest:
    return RainHttpRequest("GET", f"/cards/{quote(card_ref, safe='')}")


def lifecycle(
    config: RainLiveConfig, card_ref: str, idempotency_key: str, status: str
) -> RainHttpRequest:
    return RainHttpRequest(
        "PATCH",
        f"/cards/{quote(card_ref, safe='')}",
        payload={"status": status},
        headers={config.idempotency_header: idempotency_key},
    )


def transactions(card_ref: str, status: CardAuthStatus) -> RainHttpRequest:
    rain_status = {
        CardAuthStatus.PENDING: "pending",
        CardAuthStatus.SETTLED: "completed",
        CardAuthStatus.DECLINED: "declined",
        CardAuthStatus.REVERSED: "reversed",
    }[status]
    return RainHttpRequest(
        "GET",
        "/transactions",
        query={"cardId": card_ref, "type": "spend", "status": rain_status, "limit": 100},
    )


def authorizations(card_ref: str) -> RainHttpRequest:
    return RainHttpRequest(
        "GET",
        "/transactions",
        query={"cardId": card_ref, "type": "spend", "limit": 100},
    )


def balance(config: RainLiveConfig) -> RainHttpRequest:
    return RainHttpRequest("GET", f"/companies/{quote(config.company_id, safe='')}/balances")


def balance_snapshot(response: object) -> RainBalance:
    body = object_body(response, "balance")
    return RainBalance(
        credit_limit=required_int(body, "creditLimit"),
        pending_charges=required_int(body, "pendingCharges"),
        posted_charges=required_int(body, "postedCharges"),
        balance_due=required_int(body, "balanceDue"),
        spending_power=required_int(body, "spendingPower"),
    )
