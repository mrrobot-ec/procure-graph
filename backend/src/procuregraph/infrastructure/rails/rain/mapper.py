"""The sole anti-corruption boundary for Rain status and field vocabulary."""

from __future__ import annotations

from datetime import datetime

from procuregraph.domain.payment.credential import CredentialState
from procuregraph.infrastructure.rails.rain.store import (
    AuthorizationState,
    CardRecord,
    LimitMode,
    TransactionRecord,
)


class RainMapper:
    """Translate internal records to and from community-corroborated Rain shapes."""

    def card(self, card: CardRecord) -> dict[str, object]:
        """Map a credential without leaking PAN/CVC."""
        return {
            "id": card.id,
            "userId": card.user_id,
            "status": self._card_status(card.state),
            "limit": {
                "amount": card.limit.amount_cents,
                "frequency": self._limit_frequency(card.limit.mode),
            },
            "configuration": {"displayName": card.display_name},
            "last4": card.last4,
            "expirationMonth": card.expiration_month,
            "expirationYear": card.expiration_year,
        }

    def transaction(self, transaction: TransactionRecord) -> dict[str, object]:
        """Map every approved or declined authorization to the verified subset."""
        return {
            "id": transaction.id,
            "type": "spend",
            "cardId": transaction.card_id,
            "cardType": "virtual",
            "amount": transaction.amount_cents,
            "currency": transaction.currency,
            "authorizedAmount": transaction.amount_cents,
            "merchantName": transaction.merchant_name,
            "merchantCategory": "mock",
            "merchantCategoryCode": transaction.merchant_category_code,
            "merchantId": transaction.merchant_id,
            "status": self._transaction_status(transaction.state),
            "declinedReason": transaction.declined_reason,
            "authorizedAt": _wire_datetime(transaction.authorized_at),
            "postedAt": _wire_datetime(transaction.posted_at),
        }

    def credential_state(self, rain_status: str) -> CredentialState:
        """Translate the four observed issuer statuses to internal vocabulary."""
        states = {
            "notActivated": CredentialState.LOCKED,
            "active": CredentialState.ACTIVE,
            "locked": CredentialState.LOCKED,
            "canceled": CredentialState.RETIRED,
        }
        try:
            return states[rain_status]
        except KeyError as error:
            raise ValueError(f"unknown Rain card status: {rain_status}") from error

    def authorization_state(self, rain_status: str) -> AuthorizationState:
        """Translate issuer transaction status to the internal lifecycle."""
        states = {
            "pending": AuthorizationState.AUTHORIZED,
            "completed": AuthorizationState.SETTLED,
            "declined": AuthorizationState.REJECTED,
            "reversed": AuthorizationState.REVERSED,
        }
        try:
            return states[rain_status]
        except KeyError as error:
            raise ValueError(f"unknown Rain transaction status: {rain_status}") from error

    @staticmethod
    def _card_status(state: CredentialState) -> str:
        if state is CredentialState.ACTIVE:
            return "active"
        if state is CredentialState.LOCKED:
            return "locked"
        return "canceled"

    @staticmethod
    def _limit_frequency(mode: LimitMode) -> str:
        return "perAuthorization" if mode is LimitMode.PER_AUTHORIZATION else "allTime"

    @staticmethod
    def _transaction_status(state: AuthorizationState) -> str:
        return {
            AuthorizationState.AUTHORIZED: "pending",
            AuthorizationState.SETTLED: "completed",
            AuthorizationState.REJECTED: "declined",
            AuthorizationState.REVERSED: "reversed",
            AuthorizationState.REFUNDED: "reversed",
        }[state]


def _wire_datetime(value: datetime | None) -> str | None:
    return value.isoformat().replace("+00:00", "Z") if value is not None else None
