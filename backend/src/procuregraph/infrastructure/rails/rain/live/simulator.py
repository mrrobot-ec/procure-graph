"""Rain's real sandbox authorization and settlement simulation capability."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from procuregraph.application.ports.card_authorization import (
    CardAuthorizationRequest,
    CardAuthorizationResult,
)
from procuregraph.application.ports.errors import CardRailError
from procuregraph.infrastructure.rails.rain.live.client import RainApiClient, RainApiResponse
from procuregraph.infrastructure.rails.rain.live.errors import (
    RainLiveError,
    inactive_card_error,
)
from procuregraph.infrastructure.rails.rain.live.mapper import (
    LiveRainMapper,
    RainHttpRequest,
    RainSimulationResult,
)
from procuregraph.infrastructure.rails.rain.merchant_adapter import MerchantProfile


@dataclass(frozen=True, slots=True)
class RainSandboxDecision:
    """Mapped decision plus Rain's verbatim response for live evidence."""

    transaction_id: str
    status: str
    declined_reason: str | None
    raw_json: str
    completion_reason: str | None = None


class LiveRainSandboxSimulator:
    """Drive sandbox funding, authorization, and settlement endpoints directly."""

    def __init__(self, client: RainApiClient, mapper: LiveRainMapper) -> None:
        self._client = client
        self._mapper = mapper

    async def fund_collateral(self, contract_id: str, amount_minor: int) -> str:
        """Create sandbox-only rUSD collateral and return Rain's correlation id."""
        return await self._exchange(
            lambda: self._mapper.fund_collateral(contract_id, amount_minor),
            lambda response: self._mapper.funded_transaction_id(response.body),
        )

    async def authorize(
        self,
        card_ref: str,
        merchant: MerchantProfile,
        amount_minor: int,
        idempotency_key: str,
    ) -> RainSandboxDecision:
        """Ask Rain to authorize; declineReason is deliberately never forced."""
        return await self._exchange(
            lambda: self._mapper.simulate_authorization(
                card_ref, merchant, amount_minor, idempotency_key
            ),
            lambda response: _decision(
                self._mapper.simulation_result(response.body), response.raw_body
            ),
        )

    async def settle(
        self, transaction_id: str, amount_minor: int, idempotency_key: str
    ) -> RainSandboxDecision:
        """Settle an approved authorization through Rain's sandbox endpoint."""
        return await self._exchange(
            lambda: self._mapper.settle(transaction_id, amount_minor, idempotency_key),
            lambda response: _decision(
                self._mapper.simulation_result(response.body), response.raw_body
            ),
        )

    async def reverse(self, transaction_id: str, idempotency_key: str) -> RainSandboxDecision:
        """Fully reverse an open authorization as the sandbox rollback action."""
        return await self._exchange(
            lambda: self._mapper.reverse(transaction_id, idempotency_key),
            lambda response: _decision(
                self._mapper.simulation_result(response.body), response.raw_body
            ),
        )

    async def refund(self, transaction_id: str, idempotency_key: str) -> RainSandboxDecision:
        """Fully refund a settled transaction as the sandbox rollback action."""
        return await self._exchange(
            lambda: self._mapper.refund(transaction_id, idempotency_key),
            lambda response: _decision(
                self._mapper.simulation_result(response.body), response.raw_body
            ),
        )

    async def _exchange[MappedT](
        self,
        build_request: Callable[[], RainHttpRequest],
        map_response: Callable[[RainApiResponse], MappedT],
    ) -> MappedT:
        try:
            request = build_request()
            response = await self._client.request_with_raw(
                request.method,
                request.path,
                query=request.query,
                payload=request.payload,
                headers=request.headers,
            )
            return map_response(response)
        except RainLiveError as error:
            raise CardRailError("Rain sandbox simulation failed") from error


@dataclass(frozen=True, slots=True)
class LiveRainSandboxAuthorizationStrategy:
    """Adapt checkout merchant ids to Rain names/MCCs and settle the purchase."""

    simulator: LiveRainSandboxSimulator
    merchants: Mapping[str, MerchantProfile]

    async def authorize(self, request: CardAuthorizationRequest) -> CardAuthorizationResult:
        authorization, decision = await _authorize_only(self.simulator, self.merchants, request)
        if decision is None:
            return authorization
        settled_raw: str | None = None
        if decision.status == "authorized":
            settled = await self.simulator.settle(
                decision.transaction_id,
                request.amount.amount_minor,
                f"settle:{request.idempotency_key}",
            )
            if settled.status != "settled":
                raise CardRailError("Rain sandbox settlement did not settle")
            settled_raw = settled.raw_json
        return CardAuthorizationResult(
            approved=authorization.approved,
            auth_id=authorization.auth_id,
            declined_reason=authorization.declined_reason,
            raw_authorization=authorization.raw_authorization,
            raw_settlement=settled_raw,
        )


@dataclass(frozen=True, slots=True)
class LiveRainSandboxProbeAuthorizationStrategy:
    """Authorize proof probes and return Rain's decision without ever settling them."""

    simulator: LiveRainSandboxSimulator
    merchants: Mapping[str, MerchantProfile]

    async def authorize(self, request: CardAuthorizationRequest) -> CardAuthorizationResult:
        authorization, _ = await _authorize_only(self.simulator, self.merchants, request)
        return authorization


async def _authorize_only(
    simulator: LiveRainSandboxSimulator,
    merchants: Mapping[str, MerchantProfile],
    request: CardAuthorizationRequest,
) -> tuple[CardAuthorizationResult, RainSandboxDecision | None]:
    card_ref = request.card_ref
    merchant_id = request.merchant_id
    amount = request.amount
    if amount.currency != "USD":
        raise ValueError("Rain live authorizations require USD")
    try:
        merchant = merchants[merchant_id]
    except KeyError as error:
        raise CardRailError(f"Rain merchant profile is missing: {merchant_id}") from error
    try:
        decision = await simulator.authorize(
            card_ref, merchant, amount.amount_minor, request.idempotency_key
        )
    except CardRailError as error:
        inactive = _inactive_card_decline(error)
        if inactive is None:
            raise
        return inactive, None
    return (
        CardAuthorizationResult(
            approved=decision.status in {"authorized", "settled"},
            auth_id=decision.transaction_id,
            declined_reason=decision.declined_reason,
            raw_authorization=decision.raw_json,
        ),
        decision,
    )


def _decision(result: RainSimulationResult, raw_json: str) -> RainSandboxDecision:
    return RainSandboxDecision(
        result.transaction_id,
        result.status,
        result.declined_reason,
        raw_json,
        result.completion_reason,
    )


def _inactive_card_decline(error: CardRailError) -> CardAuthorizationResult | None:
    """Map the sandbox's observed post-use 400 into a definitive rail decline."""
    cause = inactive_card_error(error.__cause__)
    if cause is None:
        return None
    return CardAuthorizationResult(
        approved=False,
        auth_id=None,
        declined_reason="card_inactive",
        raw_authorization=cause.raw_body,
    )


__all__ = [
    "LiveRainSandboxAuthorizationStrategy",
    "LiveRainSandboxProbeAuthorizationStrategy",
    "LiveRainSandboxSimulator",
    "RainSandboxDecision",
]
