"""Application card issuance, lifecycle, and transaction-query bindings."""

from __future__ import annotations

from datetime import timedelta

from procuregraph.application.ports.card_issuance import IssueCardRequest, IssuedCard
from procuregraph.application.ports.card_rollback import (
    CardRollbackQuery,
    CardRollbackRequest,
    CardRollbackResult,
    CardRollbackState,
)
from procuregraph.application.ports.card_transactions_query import (
    CardAuthStatus,
    CardTransaction,
)
from procuregraph.application.ports.errors import CardRailError
from procuregraph.domain.payment.credential import CredentialState
from procuregraph.domain.shared.clock import Clock
from procuregraph.infrastructure.rails.rain.errors import RainMockError
from procuregraph.infrastructure.rails.rain.mapper import RainMapper
from procuregraph.infrastructure.rails.rain.mock_issuer import (
    IssueCardCommand,
    MockRainCardIssuer,
)
from procuregraph.infrastructure.rails.rain.store import (
    AuthorizationState,
    CardLimit,
    LimitMode,
    MerchantScope,
)

# The one place Rain's transaction vocabulary is translated (design/07 §3).
_VENDOR_STATE: dict[CardAuthStatus, AuthorizationState] = {
    CardAuthStatus.PENDING: AuthorizationState.AUTHORIZED,
    CardAuthStatus.SETTLED: AuthorizationState.SETTLED,
    CardAuthStatus.DECLINED: AuthorizationState.REJECTED,
    CardAuthStatus.REVERSED: AuthorizationState.REVERSED,
}


class RainCardAdapter:
    """Bind the mock engine to three consumer-driven application card ports."""

    def __init__(self, issuer: MockRainCardIssuer, clock: Clock) -> None:
        self._issuer = issuer
        self._clock = clock
        self._mapper = RainMapper()

    async def issue_card(self, request: IssueCardRequest) -> IssuedCard:
        """Issue a per-authorization scoped card without exposing its secrets."""
        if request.scope.limit.currency != "USD":
            raise ValueError("Rain mock cards require USD")
        try:
            issued = await self._issuer.issue_card(
                IssueCardCommand(
                    user_id="procuregraph-mock-user",
                    limit=CardLimit(request.scope.limit.amount_minor, LimitMode.PER_AUTHORIZATION),
                    scope=MerchantScope(
                        merchant_id=request.scope.merchant_lock,
                        merchant_name=request.scope.merchant_lock,
                        allowed_mccs=(),
                        single_use=request.scope.single_use,
                        expires_at=self._clock.now()
                        + timedelta(minutes=request.scope.expires_after_minutes),
                    ),
                    display_name=request.display_name,
                    idempotency_key=request.idempotency_key,
                )
            )
        except RainMockError as error:
            raise CardRailError("card issuance failed") from error
        return IssuedCard(issued.id)

    async def freeze_card(self, card_ref: str, idempotency_key: str) -> None:
        """Bind keyed freeze to the lifecycle port."""
        try:
            await self._issuer.freeze_card(card_ref, idempotency_key)
        except RainMockError as error:
            raise CardRailError("card freeze failed") from error

    async def retire_card(self, card_ref: str, idempotency_key: str) -> None:
        """Bind keyed retirement to the lifecycle port."""
        try:
            await self._issuer.retire_card(card_ref, idempotency_key)
        except RainMockError as error:
            raise CardRailError("card retirement failed") from error

    async def card_state(self, card_ref: str) -> CredentialState:
        """Read issuer state before a recovery worker replays a mutation."""
        try:
            return (await self._issuer.get_card(card_ref)).state
        except RainMockError as error:
            raise CardRailError("card state query failed") from error

    async def list_transactions(
        self, card_ref: str, status: CardAuthStatus
    ) -> tuple[CardTransaction, ...]:
        """Translate the neutral lifecycle to Rain's vocabulary and back again."""
        state = _VENDOR_STATE[status]
        try:
            transactions = await self._issuer.list_transactions(card_ref, state)
        except RainMockError as error:
            raise CardRailError("card transaction query failed") from error
        return tuple(
            CardTransaction(
                auth_id=transaction.id,
                merchant_id=transaction.merchant_id or "",
                amount_minor=transaction.amount_cents,
                status=status,
            )
            for transaction in transactions
        )

    async def find_issued_card(self, idempotency_key: str) -> IssuedCard | None:
        """Query-before-act: the issuer replays a prior claim by its key, or reports none."""
        try:
            found = await self._issuer.find_card_by_issue_key(idempotency_key)
        except RainMockError as error:
            raise CardRailError("issued-card query failed") from error
        return IssuedCard(found.id) if found is not None else None

    async def inspect(self, query: CardRollbackQuery) -> CardRollbackResult:
        """Return one exact mock transaction; ambiguity is never guessed through."""
        try:
            records = await self._issuer.list_transactions(query.card_ref)
        except RainMockError as error:
            raise CardRailError("card rollback query failed") from error
        matched = tuple(
            record
            for record in records
            if (
                (query.transaction_id is None or record.id == query.transaction_id)
                and record.merchant_id == query.merchant_id
                and record.amount_cents == query.amount.amount_minor
            )
        )
        if not matched:
            return CardRollbackResult(CardRollbackState.NOT_FOUND, None)
        if len(matched) != 1:
            return CardRollbackResult(CardRollbackState.UNKNOWN, None)
        record = matched[0]
        state = {
            AuthorizationState.REJECTED: CardRollbackState.DECLINED,
            AuthorizationState.AUTHORIZED: CardRollbackState.PENDING,
            AuthorizationState.SETTLED: CardRollbackState.SETTLED,
            AuthorizationState.REVERSED: CardRollbackState.REVERSED,
            AuthorizationState.REFUNDED: CardRollbackState.REFUNDED,
        }[record.state]
        return CardRollbackResult(state, record.id)

    async def reverse(self, request: CardRollbackRequest) -> CardRollbackResult:
        inspected = await self.inspect(request.query)
        if inspected.state is CardRollbackState.REVERSED:
            return inspected
        if inspected.state is not CardRollbackState.PENDING or inspected.transaction_id is None:
            return CardRollbackResult(CardRollbackState.UNKNOWN, inspected.transaction_id)
        try:
            await self._issuer.reverse_transaction(
                inspected.transaction_id, request.idempotency_key
            )
        except RainMockError as error:
            raise CardRailError("card reversal failed") from error
        return await self.inspect(request.query)

    async def refund(self, request: CardRollbackRequest) -> CardRollbackResult:
        inspected = await self.inspect(request.query)
        if inspected.state is CardRollbackState.REFUNDED:
            return inspected
        if inspected.state is not CardRollbackState.SETTLED or inspected.transaction_id is None:
            return CardRollbackResult(CardRollbackState.UNKNOWN, inspected.transaction_id)
        try:
            await self._issuer.refund_transaction(inspected.transaction_id, request.idempotency_key)
        except RainMockError as error:
            raise CardRailError("card refund failed") from error
        return await self.inspect(request.query)
