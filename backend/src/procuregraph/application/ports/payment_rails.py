"""Consumer-shaped payment-rail strategy contract and composition-owned catalog."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from procuregraph.application.ports.card_issuance import IssuedCard
from procuregraph.application.ports.x402_payment import PaymentFailure
from procuregraph.application.ports.x402_status import SettlementStatus
from procuregraph.domain.payment.card_scope import CardScope
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.shared.ids import PaymentId
from procuregraph.domain.shared.money import Money


@dataclass(frozen=True)
class PrepareRailRequest:
    scope: CardScope
    display_name: str
    idempotency_key: str


class RailPreparation(Protocol):
    """Optional preparation capability for rails that issue credentials."""

    async def prepare(self, request: PrepareRailRequest) -> IssuedCard: ...

    async def find_prepared(self, idempotency_key: str) -> IssuedCard | None: ...


@dataclass(frozen=True)
class ExecuteRailRequest:
    proposal_id: PaymentId
    idempotency_key: str
    endpoint_url: str
    merchant_id: str
    amount: Money
    credential_ref: str | None


@dataclass(frozen=True)
class QueryRailRequest:
    idempotency_key: str
    credential_ref: str | None
    expected_merchant_id: str | None = None
    expected_amount_minor: int | None = None


@dataclass(frozen=True)
class RailSettlementReport:
    status: SettlementStatus
    external_ref: str | None
    amount_minor: int | None
    merchant_id: str | None = None


@dataclass(frozen=True)
class SettlementEvidence:
    card_auth_ref: str | None
    tx_hash: str | None
    explorer_url: str | None


@dataclass(frozen=True)
class RailExecutionResult:
    """A rail submission plus typed settlement state and untrusted provider response."""

    external_ref: str
    provider_response: Mapping[str, object] | None = None
    settlement_status: SettlementStatus = SettlementStatus.UNKNOWN


class PaymentRailStrategy(Protocol):
    """All rail-varying behavior consumed by payment application services."""

    @property
    def rail(self) -> Rail: ...

    @property
    def preparation(self) -> RailPreparation | None: ...

    @property
    def provider_response_expected(self) -> bool: ...

    async def execute(
        self, request: ExecuteRailRequest
    ) -> RailExecutionResult | PaymentFailure: ...

    async def query(self, request: QueryRailRequest) -> RailSettlementReport: ...

    async def recover_provider_response(
        self, request: ExecuteRailRequest, external_ref: str
    ) -> Mapping[str, object] | None: ...

    def settlement_evidence(
        self, rail_ref: str, explorer_url: str | None
    ) -> SettlementEvidence: ...

    def audition_evidence_class(self, trial_endpoint_url: object) -> EvidenceClass | None: ...


@dataclass(frozen=True)
class PaymentRailCatalog:
    """Closed-over registry assembled at the composition edge, not in use cases."""

    strategies: tuple[PaymentRailStrategy, ...]

    def for_rail(self, rail: Rail) -> PaymentRailStrategy:
        return self._by_name(rail.value)

    def for_name(self, rail_name: str) -> PaymentRailStrategy:
        return self._by_name(rail_name)

    def _by_name(self, rail_name: str) -> PaymentRailStrategy:
        try:
            return next(
                strategy for strategy in self.strategies if strategy.rail.value == rail_name
            )
        except StopIteration as exc:
            raise LookupError(f"payment rail strategy is not registered: {rail_name}") from exc
