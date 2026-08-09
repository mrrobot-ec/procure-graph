"""PostgreSQL transactional inbox and poll-based Rain webhook retry sweep."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Final

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from procuregraph.application.payment.process_rain_webhook import ProcessRainWebhook
from procuregraph.application.ports.card_transactions_query import CardAuthStatus
from procuregraph.application.ports.rain_webhook_verifier import (
    WebhookAttemptTransition,
    WebhookEvent,
)
from procuregraph.application.ports.webhook_inbox import InboxClaim, InboxDisposition
from procuregraph.domain.payment.attempt import AttemptStatus
from procuregraph.infrastructure.db import attempt_converter
from procuregraph.infrastructure.db.reconciliation_jobs import enqueue_reconciliation_job
from procuregraph.infrastructure.db.tables import (
    payment_attempts,
    rail_operations,
    rain_webhook_events,
)

_RECEIVED: Final = "received"
_PROCESSED: Final = "processed"
_FAILED: Final = "failed"


class SqlWebhookAttemptTransitions:
    """Advance the card's active attempt using the domain's monotonic transition table."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def nudge_reconciliation(self, card_ref: str) -> bool:
        """Move early attempts forward and durably wake every reconciliation hold."""
        statement = (
            select(payment_attempts)
            .join(
                rail_operations,
                rail_operations.c.proposal_id == payment_attempts.c.proposal_id,
            )
            .where(
                rail_operations.c.rail == "rain",
                rail_operations.c.operation_type == "issue_card",
                rail_operations.c.external_ref == card_ref,
                payment_attempts.c.status != AttemptStatus.FAILED.value,
            )
            .order_by(payment_attempts.c.created_at.desc())
            .limit(1)
            .with_for_update(of=payment_attempts)
        )
        row = (await self._session.execute(statement)).mappings().one_or_none()
        if row is None:
            return False
        attempt = attempt_converter.to_domain(row)
        if attempt.status is AttemptStatus.PENDING:
            attempt.submit()
            attempt.begin_reconciliation()
        elif attempt.status is AttemptStatus.SUBMITTED:
            attempt.begin_reconciliation()
        elif attempt.status not in {
            AttemptStatus.RECONCILING,
            AttemptStatus.SETTLEMENT_UNKNOWN,
        }:
            return False
        if attempt.status is AttemptStatus.RECONCILING and str(row["status"]) != attempt.status:
            await self._session.execute(
                update(payment_attempts)
                .where(payment_attempts.c.id == attempt.id)
                .values(status=attempt.status.value)
            )
        await enqueue_reconciliation_job(self._session, attempt.id, attempt.mission_id)
        return True


class PostgresWebhookInbox:
    """Deduplicate, process, and retry Rain webhook rows transactionally."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        processor: ProcessRainWebhook | None = None,
        poll_interval_seconds: float = 1.0,
        batch_size: int = 100,
    ) -> None:
        if poll_interval_seconds <= 0:
            raise ValueError("webhook inbox poll interval must be positive")
        if batch_size <= 0:
            raise ValueError("webhook inbox batch size must be positive")
        self._sessions = sessions
        self._processor = processor
        self._poll_interval_seconds = poll_interval_seconds
        self._batch_size = batch_size

    async def claim(self, event: WebhookEvent) -> InboxClaim:
        """Insert or lock an event, processing accepted work before the transaction ends."""
        async with self._sessions() as session, session.begin():
            inserted = await _insert_event(session, event)
            if inserted:
                claim = InboxClaim(InboxDisposition.ACCEPTED)
            else:
                claim = await _existing_claim(session, event)
            if claim.disposition in {InboxDisposition.ACCEPTED, InboxDisposition.REPROCESS}:
                await self._process(session, event)
            return claim

    async def record_security_event(
        self, event_id: str, existing_hash: str, received_hash: str
    ) -> None:
        """Retain both hashes without regressing an already-processed event."""
        detail = f"payload_hash_mismatch:{existing_hash}:{received_hash}"
        async with self._sessions() as session, session.begin():
            await session.execute(
                update(rain_webhook_events)
                .where(rain_webhook_events.c.event_id == event_id)
                .values(
                    attempts=rain_webhook_events.c.attempts + 1,
                    last_error=detail,
                )
            )

    async def sweep_once(self) -> int:
        """Poll and retry one bounded batch, returning the successful count."""
        if self._processor is None:
            return 0
        async with self._sessions() as session, session.begin():
            rows = (
                (
                    await session.execute(
                        select(rain_webhook_events)
                        .where(rain_webhook_events.c.status.in_((_RECEIVED, _FAILED)))
                        .order_by(rain_webhook_events.c.received_at)
                        .limit(self._batch_size)
                        .with_for_update(skip_locked=True)
                    )
                )
                .mappings()
                .all()
            )
            processed = 0
            for row in rows:
                event = _deserialize_event(dict(row))
                if await self._process(session, event):
                    processed += 1
            return processed

    async def run_retry_sweep(self, stop: asyncio.Event) -> None:
        """Run the poller until lifespan signals shutdown."""
        while not stop.is_set():
            await self.sweep_once()
            try:
                await asyncio.wait_for(stop.wait(), timeout=self._poll_interval_seconds)
            except TimeoutError:
                continue

    async def _process(self, session: AsyncSession, event: WebhookEvent) -> bool:
        await session.execute(
            update(rain_webhook_events)
            .where(rain_webhook_events.c.event_id == event.event_id)
            .values(attempts=rain_webhook_events.c.attempts + 1, status=_RECEIVED)
        )
        if self._processor is None:
            return False
        try:
            async with session.begin_nested():
                await self._processor.apply(event, SqlWebhookAttemptTransitions(session))
        except Exception as error:
            await session.execute(
                update(rain_webhook_events)
                .where(rain_webhook_events.c.event_id == event.event_id)
                .values(status=_FAILED, last_error=_error_detail(error))
            )
            return False
        await session.execute(
            update(rain_webhook_events)
            .where(rain_webhook_events.c.event_id == event.event_id)
            .values(status=_PROCESSED, processed_at=func.now(), last_error=None)
        )
        return True


async def _insert_event(session: AsyncSession, event: WebhookEvent) -> bool:
    statement = (
        insert(rain_webhook_events)
        .values(
            event_id=event.event_id,
            payload_hash=event.payload_hash,
            status=_RECEIVED,
            payload=_serialize_event(event),
        )
        .on_conflict_do_nothing(index_elements=[rain_webhook_events.c.event_id])
        .returning(rain_webhook_events.c.event_id)
    )
    return (await session.execute(statement)).scalar_one_or_none() is not None


async def _existing_claim(session: AsyncSession, event: WebhookEvent) -> InboxClaim:
    row = (
        (
            await session.execute(
                select(rain_webhook_events)
                .where(rain_webhook_events.c.event_id == event.event_id)
                .with_for_update()
            )
        )
        .mappings()
        .one()
    )
    existing_hash = str(row["payload_hash"])
    if existing_hash != event.payload_hash:
        return InboxClaim(InboxDisposition.HASH_MISMATCH, existing_hash)
    if str(row["status"]) == _PROCESSED:
        return InboxClaim(InboxDisposition.DUPLICATE, existing_hash)
    return InboxClaim(InboxDisposition.REPROCESS, existing_hash)


def _serialize_event(event: WebhookEvent) -> dict[str, object]:
    transition = event.attempt_transition
    return {
        "kind": event.kind,
        "payload": dict(event.payload),
        "attempt_transition": (
            None
            if transition is None
            else {
                "card_ref": transition.card_ref,
                "auth_ref": transition.auth_ref,
                "status": transition.status.value,
            }
        ),
    }


def _deserialize_event(row: Mapping[str, object]) -> WebhookEvent:
    stored = row["payload"]
    if not isinstance(stored, dict):
        raise ValueError("stored Rain webhook payload must be an object")
    transition_raw = stored.get("attempt_transition")
    transition = None
    if isinstance(transition_raw, dict):
        transition = WebhookAttemptTransition(
            card_ref=str(transition_raw["card_ref"]),
            auth_ref=str(transition_raw["auth_ref"]),
            status=CardAuthStatus(str(transition_raw["status"])),
        )
    payload_raw = stored.get("payload")
    if not isinstance(payload_raw, dict):
        raise ValueError("stored Rain webhook event payload must be an object")
    payload = {str(key): str(value) for key, value in payload_raw.items()}
    return WebhookEvent(
        event_id=str(row["event_id"]),
        kind=str(stored["kind"]),
        payload_hash=str(row["payload_hash"]),
        payload=payload,
        attempt_transition=transition,
    )


def _error_detail(error: Exception) -> str:
    return f"{type(error).__name__}:{error}"[:500]


__all__ = ["PostgresWebhookInbox", "SqlWebhookAttemptTransitions"]
