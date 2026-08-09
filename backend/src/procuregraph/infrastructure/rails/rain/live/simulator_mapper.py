"""Direct Rain sandbox simulator mappings."""

from __future__ import annotations

from urllib.parse import quote

from procuregraph.infrastructure.rails.rain.live.config import RainLiveConfig
from procuregraph.infrastructure.rails.rain.live.errors import RainProtocolError
from procuregraph.infrastructure.rails.rain.live.mapping_support import (
    idempotency_marker,
    object_body,
    optional_decline_reason,
    optional_nullable_string,
    optional_string,
    required_string,
    validated_mcc,
)
from procuregraph.infrastructure.rails.rain.live.mapping_types import (
    RainHttpRequest,
    RainSimulationResult,
)
from procuregraph.infrastructure.rails.rain.merchant_adapter import MerchantProfile


def fund_collateral(contract_id: str, amount_minor: int) -> RainHttpRequest:
    if not contract_id:
        raise RainProtocolError("Rain collateral funding requires a contract id")
    if amount_minor < 0:
        raise RainProtocolError("Rain collateral funding amount must not be negative")
    return RainHttpRequest(
        "POST",
        "/simulate/collateral/fund",
        payload={"contractId": contract_id, "currency": "rusd", "amount": amount_minor},
    )


def funded_transaction_id(response: object) -> str:
    body = object_body(response, "collateral funding")
    transaction_id = optional_string(body, "transactionId")
    return transaction_id or optional_string(body, "id")


def authorize(
    config: RainLiveConfig,
    card_ref: str,
    merchant: MerchantProfile,
    amount_minor: int,
    idempotency_key: str,
) -> RainHttpRequest:
    if amount_minor <= 0:
        raise RainProtocolError("Rain authorization amount must be positive")
    validated_mcc(merchant.mcc)
    return RainHttpRequest(
        "POST",
        "/simulate/transactions/authorize",
        payload={
            "cardId": card_ref,
            "amount": amount_minor,
            "currency": "USD",
            "merchantName": f"{merchant.name} {idempotency_marker(idempotency_key)}",
            "merchantCategoryCode": merchant.mcc,
        },
        headers={config.idempotency_header: idempotency_key},
    )


def settle(
    config: RainLiveConfig,
    transaction_id: str,
    amount_minor: int,
    idempotency_key: str,
) -> RainHttpRequest:
    if amount_minor < 0:
        raise RainProtocolError("Rain settlement amount must not be negative")
    return RainHttpRequest(
        "POST",
        f"/simulate/transactions/{quote(transaction_id, safe='')}/settle",
        payload={"amount": amount_minor},
        headers={config.idempotency_header: idempotency_key},
    )


def reverse(config: RainLiveConfig, transaction_id: str, idempotency_key: str) -> RainHttpRequest:
    return _rollback(config, transaction_id, idempotency_key, "reverse")


def refund(config: RainLiveConfig, transaction_id: str, idempotency_key: str) -> RainHttpRequest:
    return _rollback(config, transaction_id, idempotency_key, "refund")


def _rollback(
    config: RainLiveConfig,
    transaction_id: str,
    idempotency_key: str,
    action: str,
) -> RainHttpRequest:
    return RainHttpRequest(
        "POST",
        f"/simulate/transactions/{quote(transaction_id, safe='')}/{action}",
        payload={},
        headers={config.idempotency_header: idempotency_key},
    )


def simulation_result(response: object) -> RainSimulationResult:
    body = object_body(response, "authorization simulation")
    status = required_string(body, "status")
    if status not in {"authorized", "declined", "settled"}:
        raise RainProtocolError(f"unknown Rain simulation status: {status}")
    return RainSimulationResult(
        transaction_id=required_string(body, "transactionId"),
        status=status,
        declined_reason=optional_decline_reason(body),
        completion_reason=optional_nullable_string(body, "completionReason"),
    )
