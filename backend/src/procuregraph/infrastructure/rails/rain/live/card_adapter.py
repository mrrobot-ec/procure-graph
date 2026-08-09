"""Live implementation of the three card ports backed by a mapped Rain client."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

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
from procuregraph.infrastructure.rails.rain.live.client import RainApiClient
from procuregraph.infrastructure.rails.rain.live.errors import (
    RainLiveError,
    inactive_card_error,
)
from procuregraph.infrastructure.rails.rain.live.mapper import (
    LiveRainMapper,
    RainAuthorization,
    RainBalance,
    RainHttpRequest,
)
from procuregraph.infrastructure.rails.rain.live.prepared_issuance import (
    PreparedRainIssuance,
    PreparedRainIssuanceStore,
)
from procuregraph.infrastructure.rails.rain.live.session_id import RainSessionIdGenerator

if TYPE_CHECKING:
    from procuregraph.infrastructure.rails.rain.live.simulator import LiveRainSandboxSimulator


class LiveRainCardAdapter:
    """Issue, reconcile, freeze, and retire live cards through the shared ports."""

    def __init__(
        self,
        client: RainApiClient,
        mapper: LiveRainMapper,
        session_ids: RainSessionIdGenerator | None = None,
        issuance_store: PreparedRainIssuanceStore | None = None,
    ) -> None:
        self._client = client
        self._mapper = mapper
        self._session_ids = session_ids
        self._issuance_store = issuance_store

    async def issue_card(self, request: IssueCardRequest) -> IssuedCard:
        """Issue a scoped card with the mandatory durable idempotency key."""
        _required_key(request.idempotency_key)
        sessionid = self._session_ids.generate().header_value if self._session_ids else None
        try:
            wire_request = self._mapper.issue(request, sessionid)
        except RainLiveError as error:
            raise CardRailError("Rain request failed") from error
        if self._session_ids is not None:
            if self._issuance_store is None:
                raise CardRailError("Rain scoped issuance has no durable request store")
            wire_request = (
                await self._issuance_store.persist_first(
                    request.idempotency_key,
                    PreparedRainIssuance.from_request(wire_request),
                )
            ).to_request()
        return await self._exchange(lambda: wire_request, self._mapper.issued_card)

    async def find_issued_card(self, idempotency_key: str) -> IssuedCard | None:
        """Query before retry and find the marker stamped by issuance."""
        _required_key(idempotency_key)
        if self._session_ids is not None:
            if self._issuance_store is None:
                raise CardRailError("Rain scoped issuance has no durable request store")
            prepared = await self._issuance_store.load(idempotency_key)
            if prepared is None:
                return None
            return await self._exchange(
                prepared.to_request,
                self._mapper.issued_card,
            )
        return await self._exchange(
            self._mapper.find_issue,
            lambda response: self._mapper.find_issued_card(response, idempotency_key),
        )

    async def get_card(self, card_ref: str) -> IssuedCard:
        """Retrieve one card for the disabled-by-default conformance pass."""
        return await self._exchange(lambda: self._mapper.card(card_ref), self._mapper.issued_card)

    async def freeze_card(self, card_ref: str, idempotency_key: str) -> None:
        """Freeze an issued card through a keyed mutation."""
        _required_key(idempotency_key)
        self._require_legacy_lifecycle()
        await self._exchange(
            lambda: self._mapper.freeze(card_ref, idempotency_key), lambda _response: None
        )

    async def retire_card(self, card_ref: str, idempotency_key: str) -> None:
        """Permanently retire an issued card through a keyed mutation."""
        _required_key(idempotency_key)
        if self._session_ids is not None:
            if await self.card_state(card_ref) is not CredentialState.RETIRED:
                raise CardRailError(
                    "Rain scoped card is not proven inactive; retirement remains on hold"
                )
            return
        await self._exchange(
            lambda: self._mapper.retire(card_ref, idempotency_key), lambda _response: None
        )

    async def card_state(self, card_ref: str) -> CredentialState:
        """Read the issuer lifecycle state before replaying a keyed mutation."""
        try:
            return await self._exchange(
                lambda: self._mapper.card(card_ref), self._mapper.card_state
            )
        except CardRailError as error:
            if inactive_card_error(error.__cause__) is not None:
                return CredentialState.RETIRED
            raise

    async def list_transactions(
        self, card_ref: str, status: CardAuthStatus
    ) -> tuple[CardTransaction, ...]:
        """Return issuer-neutral transactions in one requested lifecycle state."""
        return await self._exchange(
            lambda: self._mapper.transactions(card_ref, status),
            lambda response: self._mapper.card_transactions(response, status),
        )

    async def list_authorizations(self, card_ref: str) -> tuple[RainAuthorization, ...]:
        """Return full live decisions for confirmed sandbox checkout and demo probes."""
        return await self._exchange(
            lambda: self._mapper.authorizations(card_ref), self._mapper.authorization_records
        )

    async def get_balance(self) -> RainBalance:
        """Return spending power for the disabled-by-default conformance probe."""
        return await self._exchange(self._mapper.balance, self._mapper.balance_snapshot)

    async def _exchange[MappedT](
        self,
        build_request: Callable[[], RainHttpRequest],
        map_response: Callable[[object], MappedT],
    ) -> MappedT:
        try:
            request = build_request()
            response = await self._client.request(
                request.method,
                request.path,
                query=request.query,
                payload=request.payload,
                headers=request.headers,
            )
            return map_response(response)
        except RainLiveError as error:
            raise CardRailError("Rain request failed") from error

    def _require_legacy_lifecycle(self) -> None:
        if self._session_ids is not None:
            raise CardRailError(
                "Rain scoped-card sandbox does not expose freeze or retire operations"
            )


class LiveRainScopedRollbackAdapter:
    """Explicit query-before-act rollback operations for scoped sandbox spends."""

    def __init__(
        self,
        cards: LiveRainCardAdapter,
        simulator: LiveRainSandboxSimulator,
    ) -> None:
        self._cards = cards
        self._simulator = simulator

    async def inspect(self, query: CardRollbackQuery) -> CardRollbackResult:
        records = await self._cards.list_authorizations(query.card_ref)
        matched = tuple(
            record
            for record in records
            if (
                (query.transaction_id is None or record.auth_id == query.transaction_id)
                and record.merchant_id == query.merchant_id
                and record.amount_minor == query.amount.amount_minor
            )
        )
        if not matched:
            return CardRollbackResult(CardRollbackState.NOT_FOUND, None)
        if len(matched) != 1:
            return CardRollbackResult(CardRollbackState.UNKNOWN, None)
        transaction = matched[0]
        state = (
            CardRollbackState.REFUNDED
            if transaction.refund_method is not None
            else {
                CardAuthStatus.DECLINED: CardRollbackState.DECLINED,
                CardAuthStatus.PENDING: CardRollbackState.PENDING,
                CardAuthStatus.SETTLED: CardRollbackState.SETTLED,
                CardAuthStatus.REVERSED: CardRollbackState.REVERSED,
            }[transaction.status]
        )
        return CardRollbackResult(state, transaction.auth_id)

    async def reverse(self, request: CardRollbackRequest) -> CardRollbackResult:
        _required_key(request.idempotency_key)
        current = await self.inspect(request.query)
        if current.state is CardRollbackState.REVERSED:
            return current
        if current.state is not CardRollbackState.PENDING or current.transaction_id is None:
            return CardRollbackResult(CardRollbackState.UNKNOWN, current.transaction_id)
        decision = await self._simulator.reverse(current.transaction_id, request.idempotency_key)
        if decision.status != "authorized":
            raise CardRailError("Rain sandbox reversal was not accepted")
        verified = await self.inspect(request.query)
        return CardRollbackResult(
            verified.state,
            verified.transaction_id,
            {"raw_response": decision.raw_json, "status": decision.status},
        )

    async def refund(self, request: CardRollbackRequest) -> CardRollbackResult:
        _required_key(request.idempotency_key)
        current = await self.inspect(request.query)
        if current.state is CardRollbackState.REFUNDED:
            return current
        if current.state is not CardRollbackState.SETTLED or current.transaction_id is None:
            return CardRollbackResult(CardRollbackState.UNKNOWN, current.transaction_id)
        decision = await self._simulator.refund(current.transaction_id, request.idempotency_key)
        if decision.status != "settled" or decision.completion_reason != "REFUND":
            raise CardRailError("Rain sandbox refund was not accepted")
        verified = await self.inspect(request.query)
        return CardRollbackResult(
            verified.state,
            verified.transaction_id,
            {
                "raw_response": decision.raw_json,
                "status": decision.status,
                "completion_reason": decision.completion_reason,
            },
        )


class LiveRainUnsupportedRollbackAdapter:
    """Fail-closed boundary for live products without documented rollback APIs."""

    def __init__(self, cards: LiveRainCardAdapter) -> None:
        self._cards = cards

    async def inspect(self, query: CardRollbackQuery) -> CardRollbackResult:
        matches = []
        for status, state in (
            (CardAuthStatus.PENDING, CardRollbackState.PENDING),
            (CardAuthStatus.SETTLED, CardRollbackState.SETTLED),
            (CardAuthStatus.DECLINED, CardRollbackState.DECLINED),
            (CardAuthStatus.REVERSED, CardRollbackState.REVERSED),
        ):
            for transaction in await self._cards.list_transactions(query.card_ref, status):
                if (
                    (query.transaction_id is None or transaction.auth_id == query.transaction_id)
                    and transaction.merchant_id == query.merchant_id
                    and transaction.amount_minor == query.amount.amount_minor
                ):
                    matches.append((transaction.auth_id, state))
        if not matches:
            return CardRollbackResult(CardRollbackState.NOT_FOUND, None)
        if len(matches) != 1:
            return CardRollbackResult(CardRollbackState.UNKNOWN, None)
        transaction_id, state = matches[0]
        return CardRollbackResult(state, transaction_id)

    async def reverse(self, request: CardRollbackRequest) -> CardRollbackResult:
        del request
        raise CardRailError("Rain live reversal API is not configured")

    async def refund(self, request: CardRollbackRequest) -> CardRollbackResult:
        del request
        raise CardRailError("Rain live refund API is not configured")


def _required_key(value: str) -> str:
    if not value.strip():
        raise CardRailError("Rain card mutation requires an idempotency key")
    return value


__all__ = [
    "LiveRainCardAdapter",
    "LiveRainScopedRollbackAdapter",
    "LiveRainUnsupportedRollbackAdapter",
]
