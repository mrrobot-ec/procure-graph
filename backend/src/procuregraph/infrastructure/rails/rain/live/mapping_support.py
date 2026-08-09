"""Shared validation primitives for cohesive Rain mapping modules."""

from __future__ import annotations

import re
from datetime import UTC, datetime

from procuregraph.application.ports.card_transactions_query import CardAuthStatus
from procuregraph.domain.payment.credential import CredentialState
from procuregraph.infrastructure.rails.rain.live.errors import RainProtocolError


def display_name(display_name: str, idempotency_key: str) -> str:
    return f"{display_name} {idempotency_marker(idempotency_key)}"


def idempotency_marker(idempotency_key: str) -> str:
    return f"[procuregraph:{idempotency_key}]"


def operation_key(spend: dict[str, object]) -> str | None:
    name = optional_string(spend, "merchantName")
    matched = re.search(r"\[procuregraph:([^\]]+)]", name)
    return matched.group(1) if matched is not None else None


def object_body(response: object, label: str) -> dict[str, object]:
    if not isinstance(response, dict):
        raise RainProtocolError(f"Rain {label} response must be an object")
    return {str(key): value for key, value in response.items()}


def items(response: object, collection_name: str) -> tuple[dict[str, object], ...]:
    raw: object = response
    if isinstance(response, dict):
        for key in (collection_name, "data", "results"):
            candidate = response.get(key)
            if isinstance(candidate, list):
                raw = candidate
                break
    if not isinstance(raw, list):
        raise RainProtocolError(f"Rain {collection_name} response must be a list")
    if not all(isinstance(item, dict) for item in raw):
        raise RainProtocolError(f"Rain {collection_name} entries must be objects")
    return tuple({str(key): value for key, value in item.items()} for item in raw)


def required_string(item: dict[str, object], field: str) -> str:
    value = item.get(field)
    if not isinstance(value, str) or not value:
        raise RainProtocolError(f"Rain response field {field} must be a non-empty string")
    return value


def optional_string(item: dict[str, object], field: str) -> str:
    value = item.get(field)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise RainProtocolError(f"Rain response field {field} must be a string or null")
    return value


def optional_nullable_string(item: dict[str, object], field: str) -> str | None:
    value = item.get(field)
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise RainProtocolError(f"Rain response field {field} must be a non-empty string or null")
    return value


def required_int(item: dict[str, object], field: str) -> int:
    value = item.get(field)
    if not isinstance(value, int) or isinstance(value, bool):
        raise RainProtocolError(f"Rain response field {field} must be an integer")
    return value


def optional_decline_reason(item: dict[str, object]) -> str | None:
    value = item.get("declinedReason")
    if value is None:
        return None
    if not isinstance(value, str):
        raise RainProtocolError("Rain response field declinedReason must be a string or null")
    if value in {"scoped card mcc not allowed", "scoped_card_mcc_not_allowed"}:
        return "blocked_mcc"
    return value


def transaction_status(value: object) -> CardAuthStatus:
    mapping = {
        "pending": CardAuthStatus.PENDING,
        "completed": CardAuthStatus.SETTLED,
        "declined": CardAuthStatus.DECLINED,
        "reversed": CardAuthStatus.REVERSED,
    }
    try:
        return mapping[str(value)]
    except KeyError as error:
        raise RainProtocolError(f"unknown Rain transaction status: {value}") from error


def credential_state(value: str) -> CredentialState:
    mapping = {
        "notActivated": CredentialState.LOCKED,
        "active": CredentialState.ACTIVE,
        "locked": CredentialState.LOCKED,
        "canceled": CredentialState.RETIRED,
    }
    try:
        return mapping[value]
    except KeyError as error:
        raise RainProtocolError(f"unknown Rain card status: {value}") from error


def validated_mcc(value: str) -> str:
    if re.fullmatch(r"[0-9]{4}", value) is None:
        raise RainProtocolError(f"Rain merchant MCC must be four digits: {value}")
    return value


def utc_now() -> datetime:
    return datetime.now(UTC)
