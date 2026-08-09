"""prepare_rail: claim-then-act card issuance — the claim commits BEFORE the call.

A crash between claim and act leaves an in_progress rail operation. Resume
NEVER re-issues: it asks the issuer for the card that claim may already have
created (query-before-act), finalizes when found, and otherwise marks the
operation `unknown` with an `issuance_unknown` ledger entry for a poller or a
human (design/04 Layer 3; round-10 item 8).

The durable marker is the rail-operation row itself, not a reconciliation case:
`reconciliation_cases.attempt_id` is NOT NULL (design/02 §3) and issuance
happens before any attempt exists, so there is nothing to attach a case to yet.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from procuregraph.application.payment.card_reference import issue_key
from procuregraph.application.payment.digests import request_digest
from procuregraph.application.ports.card_issuance import IssuedCard
from procuregraph.application.ports.payment_rails import (
    PaymentRailCatalog,
    PrepareRailRequest,
    RailPreparation,
)
from procuregraph.application.ports.payment_transactions import PrepareRailTransactionFactory
from procuregraph.application.ports.rail_operations import (
    RailOperation,
    RailOperationStatus,
    RailOperationType,
)
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.payment.card_scope import CardScope
from procuregraph.domain.payment.credential import Credential
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.id_generator import IdGenerator
from procuregraph.domain.shared.ids import CredentialId, MissionId, PaymentId

ISSUANCE_UNKNOWN = "issuance_unknown"
ISSUANCE_UNKNOWN_EVENT = "rail.issuance_unknown"


@dataclass(frozen=True)
class PrepareRailCommand:
    mission_id: MissionId
    proposal_id: PaymentId


@dataclass(frozen=True)
class PrepareRailResult:
    credential_id: CredentialId | None
    card_ref: str | None
    replayed: bool = False
    issuance_unknown: bool = False


@dataclass(frozen=True)
class PrepareRail:
    """Issue the single scoped card for a reserved rain_card proposal; x402 needs none."""

    uow: PrepareRailTransactionFactory
    rails: PaymentRailCatalog
    ids: IdGenerator
    clock: Clock
    scope_window_minutes: int = 20

    async def execute(self, command: PrepareRailCommand) -> PrepareRailResult:
        key = issue_key(command.proposal_id)
        async with self.uow() as uow:
            proposal = await uow.proposals.get_for_update(command.proposal_id)
            if proposal.offer_id is None:
                raise RuntimeError(f"proposal {proposal.id} has no authorized offer")
            offer = await uow.offers.get(proposal.offer_id)
            if offer.mission_id != proposal.mission_id or offer.provider_id != proposal.provider_id:
                raise RuntimeError(f"proposal {proposal.id} offer binding is invalid")
            preparation = self.rails.for_rail(proposal.rail).preparation
            if preparation is None:
                return PrepareRailResult(credential_id=None, card_ref=None)
            scope = CardScope(
                merchant_lock=offer.merchant_id,
                limit=proposal.amount,
                expires_after_minutes=self.scope_window_minutes,
            )
            existing = await uow.rail_operations.by_key(
                proposal.rail, RailOperationType.ISSUE_CARD, key
            )
            if existing is None:
                operation = self._claim(command, proposal.rail, scope, key)
                await uow.rail_operations.add(operation)
                await uow.commit()
        if existing is not None:
            return await self._resume(command, scope, existing, key, preparation)
        card = await preparation.prepare(
            PrepareRailRequest(scope=scope, display_name=str(operation.id), idempotency_key=key)
        )
        return await self._finalize(command, scope, operation.id, card)

    def _claim(
        self, command: PrepareRailCommand, rail: Rail, scope: CardScope, key: str
    ) -> RailOperation:
        return RailOperation(
            id=self.ids.new_id(),
            rail=rail,
            operation_type=RailOperationType.ISSUE_CARD,
            proposal_id=command.proposal_id,
            idempotency_key=key,
            request_digest=request_digest(
                {
                    "merchant_lock": scope.merchant_lock,
                    "limit_minor": scope.limit.amount_minor,
                    "expires_after_minutes": scope.expires_after_minutes,
                }
            ),
        )

    async def _resume(
        self,
        command: PrepareRailCommand,
        scope: CardScope,
        existing: RailOperation,
        key: str,
        preparation: RailPreparation,
    ) -> PrepareRailResult:
        """A claim already exists: replay it, or find its card — never re-issue."""
        if existing.status is RailOperationStatus.SUCCEEDED:
            async with self.uow() as uow:
                credential = await uow.credentials.for_proposal(command.proposal_id)
            return PrepareRailResult(
                credential_id=credential.id if credential is not None else None,
                card_ref=existing.external_ref,
                replayed=True,
            )
        found = await preparation.find_prepared(key)
        if found is None:
            return await self._record_issuance_unknown(command, existing)
        return await self._finalize(command, scope, existing.id, found, replayed=True)

    async def _record_issuance_unknown(
        self, command: PrepareRailCommand, existing: RailOperation
    ) -> PrepareRailResult:
        async with self.uow() as uow:
            await uow.rail_operations.mark_unknown(existing.id, ISSUANCE_UNKNOWN)
            await uow.ledger_head.append(
                command.mission_id,
                EventDraft(
                    event_type=ISSUANCE_UNKNOWN_EVENT,
                    occurred_at=self.clock.now(),
                    payment_id=command.proposal_id,
                    payload={"rail_operation_id": str(existing.id)},
                ),
            )
            await uow.commit()
        return PrepareRailResult(credential_id=None, card_ref=None, issuance_unknown=True)

    async def _finalize(
        self,
        command: PrepareRailCommand,
        scope: CardScope,
        operation_id: UUID,
        card: IssuedCard,
        *,
        replayed: bool = False,
    ) -> PrepareRailResult:
        issued_at = self.clock.now()
        async with self.uow() as uow:
            credential = await uow.credentials.for_proposal(command.proposal_id)
            if credential is None:
                credential = Credential(
                    id=CredentialId(self.ids.new_id()),
                    proposal_id=command.proposal_id,
                    scope=scope,
                )
                await uow.credentials.add(credential)
            await uow.rail_operations.complete(operation_id, card.card_ref)
            await uow.ledger_head.append(
                command.mission_id,
                EventDraft(
                    event_type="credential.issued",
                    occurred_at=issued_at,
                    payment_id=command.proposal_id,
                    payload={
                        "merchant_lock": scope.merchant_lock,
                        "limit_minor": scope.limit.amount_minor,
                        "expires_after_minutes": scope.expires_after_minutes,
                        "expires_at": (
                            issued_at + timedelta(minutes=scope.expires_after_minutes)
                        ).isoformat(),
                        "state": "active",
                        "single_use": scope.single_use,
                    },
                ),
            )
            await uow.commit()
        return PrepareRailResult(
            credential_id=credential.id, card_ref=card.card_ref, replayed=replayed
        )
