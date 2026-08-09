"""SQL persistence for crash-safe live card-scope proof operations."""

from __future__ import annotations

from typing import cast, overload
from uuid import uuid4

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from procuregraph.application.payment.digests import request_digest
from procuregraph.application.payment.operation_leases import acquire_operation, lease_deadline
from procuregraph.application.ports.card_authorization import CardAuthorizationResult
from procuregraph.application.ports.card_probe_repository import (
    ACTIVE_SCOPE_PROBE,
    RETIRED_CARD_PROBE,
    CardProbeContext,
    CardProbeInProgressError,
    CardProbeTarget,
)
from procuregraph.application.ports.rail_operations import (
    RailOperation,
    RailOperationStatus,
    RailOperationType,
)
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.evidence.hashing import JsonValue
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.ids import MissionId, PaymentId
from procuregraph.domain.shared.money import USD, Money
from procuregraph.infrastructure.db.ledger_head_repository import SqlLedgerHeadRepository
from procuregraph.infrastructure.db.rail_operations_repository import (
    SqlRailOperationsRepository,
)
from procuregraph.infrastructure.db.tables import events, payment_proposals, rail_operations

DEMO_CARD_PROBES_REQUESTED = "demo.card_probes_requested"
CARD_AUTHORIZATION_PROBED = "credential.auth_declined"
RAIN_SANDBOX_SIMULATED = "rain.sandbox_simulated"
SCOPE_EXHAUSTED = "credential.scope_exhausted"


class CardProbePersistenceError(RuntimeError):
    """A requested graph proof is missing durable payment/card prerequisites."""


class SqlCardProbeRepository:
    """Persist requests, exact operation claims, and genuine issuer decisions."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession], clock: Clock) -> None:
        self._sessions = sessions
        self._clock = clock

    async def request(self, mission_id: MissionId) -> None:
        if await self._event_exists(mission_id, DEMO_CARD_PROBES_REQUESTED):
            return
        await self._append_all(
            mission_id,
            (
                EventDraft(
                    event_type=DEMO_CARD_PROBES_REQUESTED,
                    occurred_at=self._clock.now(),
                    payload={"mode": "real_issuer_calls"},
                ),
            ),
        )

    @overload
    async def pending_active(self, card_ref: str) -> CardProbeContext | None: ...

    @overload
    async def pending_active(
        self, card_ref: str, merchant_id: str, amount: Money
    ) -> CardProbeTarget | None: ...

    async def pending_active(
        self,
        card_ref: str,
        merchant_id: str | None = None,
        amount: Money | None = None,
    ) -> CardProbeTarget | CardProbeContext | None:
        located = await self._locate_card(card_ref=card_ref)
        if located is None:
            return None
        context, located_card_ref = located
        requested = await self._event_exists(context.mission_id, DEMO_CARD_PROBES_REQUESTED)
        recorded = await self._event_exists(
            context.mission_id, CARD_AUTHORIZATION_PROBED, ACTIVE_SCOPE_PROBE
        )
        if not requested or recorded:
            return None
        if merchant_id is None or amount is None:
            return context
        return CardProbeTarget(context, ACTIVE_SCOPE_PROBE, located_card_ref, merchant_id, amount)

    async def card_for_mission(self, mission_id: MissionId) -> tuple[CardProbeContext, str] | None:
        """Read the issued card linked to a mission for reporting."""
        return await self._locate_card(mission_id=mission_id)

    async def record(
        self,
        context: CardProbeContext,
        phase: str,
        merchant_id: str,
        amount: Money,
        result: CardAuthorizationResult,
    ) -> None:
        """Record a decision made by a compatibility/reporting caller."""
        target = CardProbeTarget(context, phase, "", merchant_id, amount)
        await self._append_all(
            context.mission_id,
            self._probe_drafts(target, result, self._probe_payload(target, result)),
        )

    async def pending_retired(self, mission_id: MissionId) -> CardProbeTarget | None:
        if not await self._event_exists(mission_id, DEMO_CARD_PROBES_REQUESTED):
            return None
        if await self._event_exists(mission_id, CARD_AUTHORIZATION_PROBED, RETIRED_CARD_PROBE):
            return None
        if not await self._event_exists(mission_id, "credential.retired"):
            raise CardProbePersistenceError("retirement proof ran before credential retirement")
        located = await self._locate_card(mission_id=mission_id)
        if located is None:
            raise CardProbePersistenceError("retirement proof has no durable issued card")
        context, card_ref = located
        settled = await self._settled_payment(context)
        if settled is None:
            raise CardProbePersistenceError("retirement proof has no settled Rain payment")
        return CardProbeTarget(
            context,
            RETIRED_CARD_PROBE,
            card_ref,
            str(settled["provider_id"]),
            Money(int(cast(int, settled["amount_minor"])), USD),
        )

    async def claim(self, target: CardProbeTarget) -> RailOperation | None:
        """Commit the exact unique probe request before an issuer authorization."""
        key = f"probe:{target.phase}:{target.context.payment_id}"
        owner = uuid4()
        async with self._sessions() as session, session.begin():
            await session.execute(
                select(payment_proposals.c.id)
                .where(payment_proposals.c.id == target.context.payment_id)
                .with_for_update()
            )
            operations = SqlRailOperationsRepository(session)
            existing = await operations.by_key(
                Rail.RAIN_CARD, RailOperationType.PROBE_AUTHORIZATION, key
            )
            if existing is not None:
                if existing.status is RailOperationStatus.SUCCEEDED:
                    return None
                if not await acquire_operation(operations, existing, owner, self._clock.now()):
                    raise CardProbeInProgressError(f"probe {key} is already in progress")
                return existing
            operation = RailOperation(
                id=uuid4(),
                rail=Rail.RAIN_CARD,
                operation_type=RailOperationType.PROBE_AUTHORIZATION,
                proposal_id=target.context.payment_id,
                idempotency_key=key,
                request_digest=request_digest(
                    {
                        "card_ref": target.card_ref,
                        "merchant_id": target.merchant_id,
                        "amount_minor": target.amount.amount_minor,
                        "currency": target.amount.currency,
                        "phase": target.phase,
                    }
                ),
                owner=owner,
                lease_expires_at=lease_deadline(self._clock.now()),
                recovery_payload={
                    "mission_id": str(target.context.mission_id),
                    "payment_id": str(target.context.payment_id),
                    "card_ref": target.card_ref,
                    "merchant_id": target.merchant_id,
                    "amount_minor": target.amount.amount_minor,
                    "currency": target.amount.currency,
                    "phase": target.phase,
                },
            )
            await operations.add(operation)
            return operation

    async def complete(
        self,
        target: CardProbeTarget,
        result: CardAuthorizationResult,
        operation: RailOperation,
    ) -> None:
        """Atomically ledger the decision and finalize its durable claim."""
        payload = self._probe_payload(target, result)
        drafts = self._probe_drafts(target, result, payload)
        async with self._sessions() as session, session.begin():
            ledger = SqlLedgerHeadRepository(session)
            for draft in drafts:
                await ledger.append(target.context.mission_id, draft)
            await SqlRailOperationsRepository(session).complete(
                operation.id,
                result.auth_id,
                {
                    "approved": result.approved,
                    "declined_reason": result.declined_reason,
                },
            )

    async def record_checkout(
        self,
        card_ref: str,
        merchant_id: str,
        amount: Money,
        result: CardAuthorizationResult,
    ) -> None:
        located = await self._locate_card(card_ref=card_ref)
        if located is None:
            return
        context, _ = located
        await self._append_all(
            context.mission_id,
            (
                EventDraft(
                    event_type=RAIN_SANDBOX_SIMULATED,
                    occurred_at=self._clock.now(),
                    payment_id=context.payment_id,
                    payload={
                        "phase": "checkout",
                        "merchant": merchant_id,
                        "amount_minor": amount.amount_minor,
                        "auth_id": result.auth_id,
                        "authorize_raw_response": result.raw_authorization,
                        "settle_raw_response": result.raw_settlement,
                    },
                ),
            ),
        )

    def _probe_payload(
        self, target: CardProbeTarget, result: CardAuthorizationResult
    ) -> dict[str, JsonValue]:
        payload: dict[str, JsonValue] = {
            "phase": target.phase,
            "merchant": target.merchant_id,
            "status": "approved" if result.approved else "declined",
            "amount_minor": target.amount.amount_minor,
            "auth_id": result.auth_id,
            "declined_reason": result.declined_reason,
        }
        if result.raw_authorization is not None:
            payload["raw_response"] = result.raw_authorization
        return payload

    def _probe_drafts(
        self,
        target: CardProbeTarget,
        result: CardAuthorizationResult,
        payload: dict[str, JsonValue],
    ) -> tuple[EventDraft, ...]:
        drafts = [
            EventDraft(
                event_type=CARD_AUTHORIZATION_PROBED,
                occurred_at=self._clock.now(),
                payment_id=target.context.payment_id,
                payload=payload,
            )
        ]
        if (
            target.phase == RETIRED_CARD_PROBE
            and result.raw_authorization is not None
            and result.declined_reason in {"account_credit_limit_exceeded", "card_inactive"}
        ):
            drafts.append(
                EventDraft(
                    event_type=SCOPE_EXHAUSTED,
                    occurred_at=self._clock.now(),
                    payment_id=target.context.payment_id,
                    payload={
                        "state": "scope_exhausted",
                        "provenance": "sandbox: no retire endpoint",
                        "auth_id": result.auth_id,
                        "declined_reason": result.declined_reason,
                        "raw_response": result.raw_authorization,
                    },
                )
            )
        return tuple(drafts)

    async def _event_exists(
        self, mission_id: MissionId, event_type: str, phase: str | None = None
    ) -> bool:
        predicates = [events.c.mission_id == mission_id, events.c.type == event_type]
        if phase is not None:
            predicates.append(events.c.payload["phase"].astext == phase)
        async with self._sessions() as session:
            return bool(await session.scalar(select(exists().where(*predicates))))

    async def _settled_payment(self, context: CardProbeContext) -> dict[str, JsonValue] | None:
        async with self._sessions() as session:
            payload = await session.scalar(
                select(events.c.payload)
                .where(
                    events.c.mission_id == context.mission_id,
                    events.c.payment_id == context.payment_id,
                    events.c.type == "payment.settled",
                    events.c.payload["rail"].astext == "rain_card",
                )
                .order_by(events.c.seq.desc())
                .limit(1)
            )
        return cast("dict[str, JsonValue] | None", payload)

    async def _locate_card(
        self,
        *,
        mission_id: MissionId | None = None,
        card_ref: str | None = None,
    ) -> tuple[CardProbeContext, str] | None:
        statement = (
            select(
                payment_proposals.c.mission_id,
                payment_proposals.c.id,
                rail_operations.c.external_ref,
            )
            .select_from(
                rail_operations.join(
                    payment_proposals,
                    payment_proposals.c.id == rail_operations.c.proposal_id,
                )
            )
            .where(
                rail_operations.c.operation_type == "issue_card",
                rail_operations.c.status == "succeeded",
                rail_operations.c.external_ref.is_not(None),
            )
            .order_by(rail_operations.c.submitted_at.desc())
            .limit(1)
        )
        if mission_id is not None:
            statement = statement.where(payment_proposals.c.mission_id == mission_id)
        if card_ref is not None:
            statement = statement.where(rail_operations.c.external_ref == card_ref)
        async with self._sessions() as session:
            row = (await session.execute(statement)).one_or_none()
        if row is None:
            return None
        return (
            CardProbeContext(MissionId(row.mission_id), PaymentId(row.id)),
            cast(str, row.external_ref),
        )

    async def _append_all(self, mission_id: MissionId, drafts: tuple[EventDraft, ...]) -> None:
        async with self._sessions() as session, session.begin():
            ledger = SqlLedgerHeadRepository(session)
            for draft in drafts:
                await ledger.append(mission_id, draft)


__all__ = [
    "CARD_AUTHORIZATION_PROBED",
    "DEMO_CARD_PROBES_REQUESTED",
    "RAIN_SANDBOX_SIMULATED",
    "SCOPE_EXHAUSTED",
    "CardProbePersistenceError",
    "SqlCardProbeRepository",
]
