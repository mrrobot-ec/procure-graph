"""Durably claim, execute, and prove issuer-backed card-scope checks."""

from __future__ import annotations

from dataclasses import dataclass

from procuregraph.application.ports.card_authorization import (
    CardAuthorizationPort,
    CardAuthorizationRequest,
    CardAuthorizationResult,
)
from procuregraph.application.ports.card_probe_repository import (
    CardProbeRepository,
    CardProbeTarget,
)
from procuregraph.domain.shared.ids import MissionId
from procuregraph.domain.shared.money import Money


class CardProbeConfigurationError(RuntimeError):
    """A requested live proof lacks the merchant fixture required to execute it."""


class CardProbeVerificationError(RuntimeError):
    """The issuer did not prove that a retired card rejects re-authorization."""


@dataclass(frozen=True, slots=True)
class ProbeCardAuthorization:
    """Consumer-side authorization plus crash-safe active/retired proof sequencing."""

    delegate: CardAuthorizationPort
    probes: CardProbeRepository
    mismatch_merchant_id: str
    probe_delegate: CardAuthorizationPort | None = None

    async def authorize(self, request: CardAuthorizationRequest) -> CardAuthorizationResult:
        result = await self.delegate.authorize(request)
        if result.raw_authorization is not None:
            await self.probes.record_checkout(
                request.card_ref, request.merchant_id, request.amount, result
            )
        return result

    async def probe_scope(self, card_ref: str, amount: Money) -> CardAuthorizationResult | None:
        if not self.mismatch_merchant_id:
            raise CardProbeConfigurationError(
                "live card probes require a conformance mismatch merchant"
            )
        target = await self.probes.pending_active(card_ref, self.mismatch_merchant_id, amount)
        if target is None:
            return None
        return await self._run(target)

    async def prove_retirement(self, mission_id: MissionId) -> bool:
        target = await self.probes.pending_retired(mission_id)
        if target is None:
            return True
        result = await self._run(target)
        if result is None:
            return True
        if result.approved:
            raise CardProbeVerificationError(
                "retired card unexpectedly authorized; mission cannot verify"
            )
        return True

    async def _run(self, target: CardProbeTarget) -> CardAuthorizationResult | None:
        operation = await self.probes.claim(target)
        if operation is None:
            return None
        authorizer = self.probe_delegate or self.delegate
        result = await authorizer.authorize(
            CardAuthorizationRequest(
                target.card_ref,
                target.merchant_id,
                target.amount,
                operation.idempotency_key,
            )
        )
        await self.probes.complete(target, result, operation)
        return result


__all__ = [
    "CardProbeConfigurationError",
    "CardProbeVerificationError",
    "ProbeCardAuthorization",
]
