"""Built-in rail strategies; composition registers the desired deployment catalog."""

from __future__ import annotations

from dataclasses import dataclass

from procuregraph.application.ports.card_authorization import (
    CardAuthorizationPort,
    CardAuthorizationRequest,
)
from procuregraph.application.ports.card_issuance import (
    CardIssuancePort,
    IssueCardRequest,
    IssuedCard,
)
from procuregraph.application.ports.card_scope_probe import CardScopeProbePort
from procuregraph.application.ports.card_transactions_query import (
    CardAuthStatus,
    CardTransaction,
    CardTransactionsQueryPort,
)
from procuregraph.application.ports.payment_rails import (
    ExecuteRailRequest,
    PrepareRailRequest,
    QueryRailRequest,
    RailExecutionResult,
    RailSettlementReport,
    SettlementEvidence,
)
from procuregraph.application.ports.provider_checkout import (
    ProviderCheckoutPort,
    ProviderCheckoutRequest,
)
from procuregraph.application.ports.provider_fulfillment import (
    ProviderFulfillmentPort,
    ProviderFulfillmentRequest,
)
from procuregraph.application.ports.x402_payment import (
    PaymentFailure,
    PaymentRequest,
    X402PaymentPort,
)
from procuregraph.application.ports.x402_status import SettlementStatus, X402StatusPort
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.scoring.evidence_class import EvidenceClass


@dataclass(frozen=True)
class RainCardPreparation:
    issuer: CardIssuancePort

    async def prepare(self, request: PrepareRailRequest) -> IssuedCard:
        return await self.issuer.issue_card(
            IssueCardRequest(
                scope=request.scope,
                display_name=request.display_name,
                idempotency_key=request.idempotency_key,
            )
        )

    async def find_prepared(self, idempotency_key: str) -> IssuedCard | None:
        return await self.issuer.find_issued_card(idempotency_key)


@dataclass(frozen=True)
class RainCardRailStrategy:
    merchant: CardAuthorizationPort
    transactions: CardTransactionsQueryPort
    preparation: RainCardPreparation
    checkout: ProviderCheckoutPort | None = None
    scope_probe: CardScopeProbePort | None = None
    fulfillment: ProviderFulfillmentPort | None = None
    strict_transaction_identity: bool = False
    rail: Rail = Rail.RAIN_CARD

    @property
    def provider_response_expected(self) -> bool:
        return self.checkout is not None or self.fulfillment is not None

    async def execute(self, request: ExecuteRailRequest) -> RailExecutionResult | PaymentFailure:
        if request.credential_ref is None:
            return PaymentFailure(
                stage="prepare",
                reason="missing_credential",
                retryable=False,
                payment_consumed=False,
            )
        if self.scope_probe is not None:
            probe = await self.scope_probe.probe_scope(request.credential_ref, request.amount)
            if probe is not None and probe.approved:
                return PaymentFailure(
                    stage="scope_probe",
                    reason="scope_probe_approved",
                    retryable=False,
                    payment_consumed=True,
                )
        if self.checkout is not None and request.endpoint_url:
            checkout = await self.checkout.checkout(
                ProviderCheckoutRequest(
                    endpoint_url=request.endpoint_url,
                    credential_ref=request.credential_ref,
                    idempotency_key=request.idempotency_key,
                )
            )
            if isinstance(checkout, PaymentFailure):
                return checkout
            return RailExecutionResult(
                checkout.external_ref,
                checkout.response_body,
                SettlementStatus.UNKNOWN,
            )
        authorization = await self.merchant.authorize(
            CardAuthorizationRequest(
                request.credential_ref,
                request.merchant_id,
                request.amount,
                request.idempotency_key,
            )
        )
        if not authorization.approved:
            return PaymentFailure(
                stage="authorize",
                reason=authorization.declined_reason or "declined",
                retryable=False,
                payment_consumed=False,
            )
        external_ref = authorization.auth_id or ""
        provider_response = (
            await self._fulfill(request, external_ref) if self.fulfillment is not None else None
        )
        # The live scoped-sandbox checkout authorizes AND settles in one call, so a
        # present raw_settlement is Rain's definitive settled confirmation (the read-back
        # transaction query returns null status against this sandbox and cannot re-verify
        # it). The mock adapter never sets raw_settlement, so it stays query-gated.
        settlement_status = (
            SettlementStatus.SETTLED
            if authorization.raw_settlement is not None
            else SettlementStatus.UNKNOWN
        )
        return RailExecutionResult(
            external_ref,
            provider_response=provider_response,
            settlement_status=settlement_status,
        )

    async def query(self, request: QueryRailRequest) -> RailSettlementReport:
        if request.credential_ref is None:
            return RailSettlementReport(SettlementStatus.UNKNOWN, None, None)
        for card_status, settlement_status in (
            (CardAuthStatus.SETTLED, SettlementStatus.SETTLED),
            (CardAuthStatus.PENDING, SettlementStatus.UNKNOWN),
            (CardAuthStatus.REVERSED, SettlementStatus.FAILED),
            (CardAuthStatus.DECLINED, SettlementStatus.FAILED),
        ):
            transactions = await self.transactions.list_transactions(
                request.credential_ref, card_status
            )
            matched = tuple(
                transaction
                for transaction in transactions
                if _matches_proposal_transaction(
                    transaction,
                    request,
                    require_idempotency_tag=self.strict_transaction_identity,
                )
            )
            # More than one candidate cannot be tied to the one durable proposal
            # operation, so recovery holds rather than selecting by list order.
            if len(matched) > 1:
                return RailSettlementReport(SettlementStatus.UNKNOWN, None, None)
            if matched:
                transaction = matched[0]
                return RailSettlementReport(
                    settlement_status,
                    transaction.auth_id,
                    transaction.amount_minor,
                    transaction.merchant_id,
                )
        return RailSettlementReport(SettlementStatus.UNKNOWN, None, None)

    async def recover_provider_response(
        self, request: ExecuteRailRequest, external_ref: str
    ) -> dict[str, object] | None:
        if self.fulfillment is not None:
            return dict(await self._fulfill(request, external_ref))
        if self.checkout is None:
            return None
        checkout = await self.checkout.checkout(
            ProviderCheckoutRequest(
                endpoint_url=request.endpoint_url,
                credential_ref=request.credential_ref or "",
                idempotency_key=request.idempotency_key,
            )
        )
        return None if isinstance(checkout, PaymentFailure) else dict(checkout.response_body)

    async def _fulfill(self, request: ExecuteRailRequest, external_ref: str) -> dict[str, object]:
        if self.fulfillment is None:
            raise RuntimeError("provider fulfillment is not configured")
        return dict(
            await self.fulfillment.fulfill(
                ProviderFulfillmentRequest(
                    endpoint_url=request.endpoint_url,
                    transaction_id=external_ref,
                    idempotency_key=request.idempotency_key,
                )
            )
        )

    def settlement_evidence(self, rail_ref: str, explorer_url: str | None) -> SettlementEvidence:
        del explorer_url
        return SettlementEvidence(rail_ref, None, None)

    def audition_evidence_class(self, trial_endpoint_url: object) -> EvidenceClass | None:
        return EvidenceClass.MEASURED_TRIAL if trial_endpoint_url is not None else None


@dataclass(frozen=True)
class X402RailStrategy:
    payments: X402PaymentPort
    statuses: X402StatusPort
    preparation: None = None
    rail: Rail = Rail.X402

    @property
    def provider_response_expected(self) -> bool:
        return False

    async def execute(self, request: ExecuteRailRequest) -> RailExecutionResult | PaymentFailure:
        outcome = await self.payments.pay(
            PaymentRequest(
                endpoint_url=request.endpoint_url,
                max_amount=request.amount,
                body={"proposal_id": str(request.proposal_id)},
            ),
            idempotency_key=request.idempotency_key,
        )
        if isinstance(outcome, PaymentFailure):
            return outcome
        return RailExecutionResult(
            outcome.tx_hash or "",
            settlement_status=SettlementStatus.SETTLED,
        )

    async def query(self, request: QueryRailRequest) -> RailSettlementReport:
        report = await self.statuses.query_settlement(request.idempotency_key)
        return RailSettlementReport(report.status, report.tx_hash, report.amount_minor)

    async def recover_provider_response(
        self, request: ExecuteRailRequest, external_ref: str
    ) -> None:
        del request, external_ref

    def settlement_evidence(self, rail_ref: str, explorer_url: str | None) -> SettlementEvidence:
        resolved = explorer_url.replace("{tx}", rail_ref) if explorer_url is not None else None
        return SettlementEvidence(None, rail_ref, resolved)

    def audition_evidence_class(self, trial_endpoint_url: object) -> EvidenceClass | None:
        del trial_endpoint_url
        return EvidenceClass.MEASURED_PRODUCTION


def _matches_proposal_transaction(
    transaction: CardTransaction,
    request: QueryRailRequest,
    *,
    require_idempotency_tag: bool,
) -> bool:
    """Exclude proof authorizations and accept only the claimed proposal effect."""
    # Tagged issuer records are authoritative: a proof transaction can never be
    # mistaken for this proposal. Untagged legacy records remain candidates so
    # amount/merchant mismatches are surfaced as incidents rather than hidden.
    if transaction.idempotency_key is None:
        return not require_idempotency_tag
    return (
        transaction.idempotency_key == request.idempotency_key
        and (
            request.expected_merchant_id is None
            or transaction.merchant_id == request.expected_merchant_id
        )
        and (
            request.expected_amount_minor is None
            or transaction.amount_minor == request.expected_amount_minor
        )
    )
