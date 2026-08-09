"""Stable facade over cohesive legacy, scoped-card, and simulator mappers."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import cast

from procuregraph.application.ports.card_issuance import IssueCardRequest, IssuedCard
from procuregraph.application.ports.card_transactions_query import CardAuthStatus, CardTransaction
from procuregraph.application.ports.rain_webhook_verifier import (
    WebhookAttemptTransition,
    WebhookEvent,
)
from procuregraph.domain.payment.credential import CredentialState
from procuregraph.infrastructure.rails.rain.live import (
    legacy_mapper,
    scoped_mapper,
    simulator_mapper,
)
from procuregraph.infrastructure.rails.rain.live.config import RainLiveConfig
from procuregraph.infrastructure.rails.rain.live.errors import RainProtocolError
from procuregraph.infrastructure.rails.rain.live.mapping_support import (
    credential_state,
    idempotency_marker,
    items,
    object_body,
    operation_key,
    optional_decline_reason,
    optional_nullable_string,
    optional_string,
    required_int,
    required_string,
    transaction_status,
    utc_now,
)
from procuregraph.infrastructure.rails.rain.live.mapping_types import (
    RainAuthorization,
    RainBalance,
    RainHttpRequest,
    RainSimulationResult,
)
from procuregraph.infrastructure.rails.rain.merchant_adapter import MerchantProfile


class LiveRainMapper:
    """Keep adapter contracts stable while wire vocabularies evolve independently."""

    def __init__(
        self,
        config: RainLiveConfig,
        merchants: Mapping[str, MerchantProfile] | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._config = config
        self._merchants = dict(merchants or {})
        self._now = now or utc_now

    def issue(self, request: IssueCardRequest, sessionid: str | None = None) -> RainHttpRequest:
        if self._config.scoped_sandbox_mode:
            return scoped_mapper.issue(self._config, self._merchants, self._now, request, sessionid)
        return legacy_mapper.issue(self._config, request)

    def find_issue(self) -> RainHttpRequest:
        return legacy_mapper.find_issue(self._config)

    def find_issued_card(self, response: object, idempotency_key: str) -> IssuedCard | None:
        marker = idempotency_marker(idempotency_key)
        for card in items(response, "cards"):
            configuration = card.get("configuration")
            if not isinstance(configuration, dict):
                continue
            display_name = configuration.get("displayName")
            if isinstance(display_name, str) and marker in display_name:
                return self.issued_card(card)
        return None

    def issued_card(self, response: object) -> IssuedCard:
        body = object_body(response, "card")
        card_ref = body.get("id")
        if not isinstance(card_ref, str) or not card_ref:
            raise RainProtocolError("Rain card response is missing id")
        return IssuedCard(card_ref)

    def card(self, card_ref: str) -> RainHttpRequest:
        if self._config.scoped_sandbox_mode:
            return scoped_mapper.card(card_ref)
        return legacy_mapper.card(card_ref)

    def card_state(self, response: object) -> CredentialState:
        return credential_state(required_string(object_body(response, "card"), "status"))

    def freeze(self, card_ref: str, idempotency_key: str) -> RainHttpRequest:
        return legacy_mapper.lifecycle(self._config, card_ref, idempotency_key, "locked")

    def retire(self, card_ref: str, idempotency_key: str) -> RainHttpRequest:
        return legacy_mapper.lifecycle(self._config, card_ref, idempotency_key, "canceled")

    def transactions(self, card_ref: str, status: CardAuthStatus) -> RainHttpRequest:
        if self._config.scoped_sandbox_mode:
            return scoped_mapper.transactions(card_ref)
        return legacy_mapper.transactions(card_ref, status)

    def authorizations(self, card_ref: str) -> RainHttpRequest:
        if self._config.scoped_sandbox_mode:
            return scoped_mapper.transactions(card_ref)
        return legacy_mapper.authorizations(card_ref)

    def authorization_records(self, response: object) -> tuple[RainAuthorization, ...]:
        return tuple(
            RainAuthorization(
                auth_id=required_string(transaction, "id"),
                merchant_id=self._merchant_id(spend),
                amount_minor=required_int(spend, "amount"),
                status=transaction_status(spend.get("status")),
                declined_reason=optional_decline_reason(spend),
                refund_method=optional_nullable_string(spend, "refundMethod"),
                idempotency_key=operation_key(spend),
            )
            for transaction, spend in self._spend_items(response)
        )

    def card_transactions(
        self, response: object, expected: CardAuthStatus
    ) -> tuple[CardTransaction, ...]:
        mapped: list[CardTransaction] = []
        for transaction, spend in self._spend_items(response):
            status = transaction_status(spend.get("status"))
            if status is not expected:
                continue
            mapped.append(
                CardTransaction(
                    auth_id=required_string(transaction, "id"),
                    merchant_id=self._merchant_id(spend),
                    amount_minor=required_int(spend, "amount"),
                    status=status,
                    idempotency_key=operation_key(spend),
                )
            )
        return tuple(mapped)

    def fund_collateral(self, contract_id: str, amount_minor: int) -> RainHttpRequest:
        return simulator_mapper.fund_collateral(contract_id, amount_minor)

    def funded_transaction_id(self, response: object) -> str:
        return simulator_mapper.funded_transaction_id(response)

    def simulate_authorization(
        self,
        card_ref: str,
        merchant: MerchantProfile,
        amount_minor: int,
        idempotency_key: str,
    ) -> RainHttpRequest:
        return simulator_mapper.authorize(
            self._config, card_ref, merchant, amount_minor, idempotency_key
        )

    def settle(
        self, transaction_id: str, amount_minor: int, idempotency_key: str
    ) -> RainHttpRequest:
        return simulator_mapper.settle(self._config, transaction_id, amount_minor, idempotency_key)

    def reverse(self, transaction_id: str, idempotency_key: str) -> RainHttpRequest:
        return simulator_mapper.reverse(self._config, transaction_id, idempotency_key)

    def refund(self, transaction_id: str, idempotency_key: str) -> RainHttpRequest:
        return simulator_mapper.refund(self._config, transaction_id, idempotency_key)

    def simulation_result(self, response: object) -> RainSimulationResult:
        return simulator_mapper.simulation_result(response)

    def balance(self) -> RainHttpRequest:
        return legacy_mapper.balance(self._config)

    def balance_snapshot(self, response: object) -> RainBalance:
        return legacy_mapper.balance_snapshot(response)

    def webhook_event(self, raw_body: bytes, payload_hash: str) -> WebhookEvent:
        try:
            decoded = cast(object, json.loads(raw_body))
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise RainProtocolError("Rain webhook body is not valid JSON") from error
        body = object_body(decoded, "webhook")
        event_id = required_string(body, "id")
        resource_type = required_string(body, "resourceType")
        resource_action = required_string(body, "resourceAction")
        resource = body.get("resource")
        if not isinstance(resource, dict):
            raise RainProtocolError("Rain webhook resource must be an object")
        transition = _webhook_transition(resource_type, resource)
        return WebhookEvent(
            event_id=event_id,
            kind=f"{resource_type}/{resource_action}",
            payload_hash=payload_hash,
            payload={"raw_body": raw_body.decode("utf-8")},
            attempt_transition=transition,
        )

    def _spend_items(
        self, response: object
    ) -> tuple[tuple[dict[str, object], dict[str, object]], ...]:
        if self._config.scoped_sandbox_mode:
            return scoped_mapper.spend_items(response)
        return tuple((item, item) for item in items(response, "transactions"))

    def _merchant_id(self, spend: dict[str, object]) -> str:
        if self._config.scoped_sandbox_mode:
            return scoped_mapper.merchant_id(spend, self._merchants)
        return optional_string(spend, "merchantId")


def _webhook_transition(
    resource_type: str, resource: dict[object, object]
) -> WebhookAttemptTransition | None:
    if resource_type != "transaction":
        return None
    normalized = {str(key): value for key, value in resource.items()}
    return WebhookAttemptTransition(
        card_ref=required_string(normalized, "cardId"),
        auth_ref=required_string(normalized, "id"),
        status=transaction_status(normalized.get("status")),
    )


__all__ = [
    "LiveRainMapper",
    "RainAuthorization",
    "RainBalance",
    "RainHttpRequest",
    "RainSimulationResult",
]
