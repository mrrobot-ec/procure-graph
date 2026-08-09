"""SQL read-model adapter for ledger evidence and reconciliation proofs."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import cast
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Select,
    Text,
    case,
    column,
    distinct,
    func,
    literal_column,
    select,
    table,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from procuregraph.application.ports.ledger_queries import (
    JournalReadModel,
    LedgerEventPage,
    LedgerEventReadModel,
    LedgerSummaryReadModel,
    ReconciliationReadModel,
)
from procuregraph.domain.evidence.errors import ChainTamperedError
from procuregraph.domain.evidence.ledger import verify_chain
from procuregraph.domain.shared.ids import MissionId, PaymentId, TaskId
from procuregraph.infrastructure.db import event_converter
from procuregraph.infrastructure.db.row_types import PersistenceRow
from procuregraph.infrastructure.db.tables import (
    events,
    journal_lines,
    journals,
    mandates,
    outcome_verifications,
    payment_attempts,
    payment_proposals,
    payment_receipts,
    procurement_tasks,
    provider_offers,
    providers,
)

_UNRESOLVED_STATUSES = ("pending", "submitted", "reconciling", "settlement_unknown")

# Migration 0001 owns this read-only view; a lightweight Core table keeps the
# view out of DDL metadata while retaining typed query assembly.
_account_balances = table(
    "account_balances",
    column("account_id", postgresql.UUID(as_uuid=True)),
    column("mission_id", postgresql.UUID(as_uuid=True)),
    column("pool_id", postgresql.UUID(as_uuid=True)),
    column("kind", Text),
    column("balance_minor", BigInteger),
)


class SqlLedgerQueries:
    """Reads the internal evidence stream and derived demo-verification proof."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def events(self, mission_id: MissionId, after_seq: int, limit: int) -> LedgerEventPage:
        async with self._sessions() as session:
            rows = (
                (await session.execute(_events_statement(mission_id, after_seq, limit)))
                .mappings()
                .all()
            )
        next_seq = cast(int, rows[limit]["seq"]) if len(rows) > limit else None
        return LedgerEventPage(
            events=tuple(_event_model(row) for row in rows[:limit]),
            next_seq=next_seq,
        )

    async def summary(self, mission_id: MissionId) -> LedgerSummaryReadModel | None:
        async with self._sessions() as session:
            exists = await session.scalar(_mission_exists_statement(mission_id))
            if exists is None:
                return None
            event_rows = (await session.execute(_full_chain_statement(mission_id))).mappings().all()
            reconciliation_row = (
                (await session.execute(_reconciliation_statement(mission_id))).mappings().one()
            )
            balance_rows = (await session.execute(_balance_statement(mission_id))).mappings().all()
            journal_row = (await session.execute(_journal_statement(mission_id))).mappings().one()
        return LedgerSummaryReadModel(
            mission_id=mission_id,
            chain_valid=_chain_is_valid(event_rows),
            reconciliation=_reconciliation_model(reconciliation_row),
            journal=_journal_model(balance_rows, journal_row),
        )


def _events_statement(
    mission_id: MissionId, after_seq: int, limit: int
) -> Select[tuple[object, ...]]:
    return (
        _event_columns()
        .where(events.c.mission_id == mission_id, events.c.seq > after_seq)
        .order_by(events.c.seq)
        .limit(limit + 1)
    )


def _full_chain_statement(mission_id: MissionId) -> Select[tuple[object, ...]]:
    return _event_columns().where(events.c.mission_id == mission_id).order_by(events.c.seq)


def _event_columns() -> Select[tuple[object, ...]]:
    return cast(
        "Select[tuple[object, ...]]",
        select(
            events.c.mission_id,
            events.c.seq,
            events.c.type,
            events.c.schema_version,
            events.c.causation_id,
            events.c.task_id,
            events.c.payment_id,
            literal_column("events.trace_id", type_=Text).label("trace_id"),
            events.c.payload,
            events.c.prev_hash,
            events.c.hash,
            events.c.occurred_at,
        ),
    )


def _mission_exists_statement(mission_id: MissionId) -> Select[tuple[UUID]]:
    return select(mandates.c.id).where(mandates.c.id == mission_id)


def _reconciliation_statement(mission_id: MissionId) -> Select[tuple[object, ...]]:
    settled_events = events.alias("settled_events")
    verification_events = events.alias("verification_events")
    chain = (
        payment_proposals.join(
            procurement_tasks,
            (procurement_tasks.c.id == payment_proposals.c.task_id)
            & (procurement_tasks.c.mission_id == payment_proposals.c.mission_id),
        )
        .join(providers, providers.c.id == payment_proposals.c.provider_id)
        .outerjoin(
            provider_offers,
            (provider_offers.c.id == payment_proposals.c.offer_id)
            & (provider_offers.c.mission_id == payment_proposals.c.mission_id),
        )
        .outerjoin(
            payment_attempts,
            (payment_attempts.c.proposal_id == payment_proposals.c.id)
            & (payment_attempts.c.mission_id == payment_proposals.c.mission_id),
        )
        .outerjoin(payment_receipts, payment_receipts.c.attempt_id == payment_attempts.c.id)
        .outerjoin(
            outcome_verifications,
            (outcome_verifications.c.attempt_id == payment_attempts.c.id)
            & (outcome_verifications.c.task_id == procurement_tasks.c.id)
            & (outcome_verifications.c.mission_id == payment_proposals.c.mission_id),
        )
        .outerjoin(
            settled_events,
            (settled_events.c.mission_id == payment_proposals.c.mission_id)
            & (settled_events.c.payment_id == payment_proposals.c.id)
            & (settled_events.c.type == "payment.settled"),
        )
        .outerjoin(
            verification_events,
            (verification_events.c.mission_id == payment_proposals.c.mission_id)
            & (verification_events.c.type == "verification.completed")
            & (
                verification_events.c.payload["attempt_id"].astext
                == payment_attempts.c.id.cast(Text)
            ),
        )
    )
    confirmed = payment_attempts.c.status == "confirmed"
    mismatch = confirmed & (
        (payment_receipts.c.id.is_(None) & settled_events.c.id.is_(None))
        | (outcome_verifications.c.id.is_(None) & verification_events.c.id.is_(None))
        | (
            payment_attempts.c.rail_amount.is_not(None)
            & (payment_attempts.c.rail_amount != payment_proposals.c.amount_minor)
        )
        | (
            payment_attempts.c.rail_currency.is_not(None)
            & (payment_attempts.c.rail_currency != payment_proposals.c.currency)
        )
        | (
            payment_attempts.c.rail_ref.is_not(None)
            & (payment_receipts.c.external_ref != payment_attempts.c.rail_ref)
        )
    )
    statement = (
        select(
            func.count(distinct(payment_attempts.c.id))
            .filter(confirmed)
            .label("confirmed_attempts"),
            func.count(distinct(payment_attempts.c.id))
            .filter(payment_attempts.c.status.in_(_UNRESOLVED_STATUSES))
            .label("unresolved_attempts"),
            func.count(distinct(payment_attempts.c.id))
            .filter(mismatch)
            .label("mismatched_attempts"),
        )
        .select_from(chain)
        .where(payment_proposals.c.mission_id == mission_id)
    )
    return cast("Select[tuple[object, ...]]", statement)


def _balance_statement(mission_id: MissionId) -> Select[tuple[object, ...]]:
    statement = (
        select(
            _account_balances.c.pool_id,
            _account_balances.c.kind,
            _account_balances.c.balance_minor,
        )
        .where(
            _account_balances.c.mission_id == mission_id,
            _account_balances.c.pool_id.is_not(None),
        )
        .order_by(_account_balances.c.pool_id, _account_balances.c.kind)
    )
    return cast("Select[tuple[object, ...]]", statement)


def _journal_statement(mission_id: MissionId) -> Select[tuple[object, ...]]:
    debit_amount = case(
        (journal_lines.c.direction == "debit", journal_lines.c.amount_minor), else_=0
    )
    statement = (
        select(
            func.coalesce(
                func.sum(case((journals.c.reason == "reserve", debit_amount), else_=0)), 0
            ).label("reserved_minor"),
            func.coalesce(
                func.sum(case((journals.c.reason == "commit", debit_amount), else_=0)), 0
            ).label("committed_minor"),
            func.coalesce(
                func.sum(case((journals.c.reason == "release", debit_amount), else_=0)), 0
            ).label("released_minor"),
        )
        .select_from(journals.outerjoin(journal_lines, journal_lines.c.journal_id == journals.c.id))
        .where(journals.c.mission_id == mission_id)
    )
    return cast("Select[tuple[object, ...]]", statement)


def _event_model(row: PersistenceRow) -> LedgerEventReadModel:
    task_id = cast(UUID | None, row["task_id"])
    payment_id = cast(UUID | None, row["payment_id"])
    return LedgerEventReadModel(
        mission_id=MissionId(cast(UUID, row["mission_id"])),
        seq=cast(int, row["seq"]),
        event_type=cast(str, row["type"]),
        schema_version=cast(int, row["schema_version"]),
        occurred_at=cast(datetime, row["occurred_at"]),
        payload=cast(dict[str, object], row["payload"]),
        event_hash=bytes(cast(bytes, row["hash"])).hex(),
        previous_hash=(
            bytes(cast(bytes, row["prev_hash"])).hex() if row["prev_hash"] is not None else None
        ),
        causation_id=cast(str | None, row["causation_id"]),
        task_id=TaskId(task_id) if task_id is not None else None,
        payment_id=PaymentId(payment_id) if payment_id is not None else None,
        trace_id=cast(str | None, row["trace_id"]),
    )


def _chain_is_valid(rows: Sequence[PersistenceRow]) -> bool:
    try:
        verify_chain(tuple(event_converter.to_domain(row) for row in rows))
    except ChainTamperedError:
        return False
    return True


def _reconciliation_model(row: PersistenceRow) -> ReconciliationReadModel:
    return ReconciliationReadModel(
        confirmed_attempts=cast(int, row["confirmed_attempts"]),
        unresolved_attempts=cast(int, row["unresolved_attempts"]),
        mismatched_attempts=cast(int, row["mismatched_attempts"]),
    )


def _journal_model(
    balance_rows: Sequence[PersistenceRow], journal_row: PersistenceRow
) -> JournalReadModel:
    allocated = sum(
        cast(int, row["balance_minor"]) for row in balance_rows if row["kind"] != "funding"
    )
    return JournalReadModel(
        allocated_minor=allocated,
        reserved_minor=cast(int, journal_row["reserved_minor"]),
        committed_minor=cast(int, journal_row["committed_minor"]),
        released_minor=cast(int, journal_row["released_minor"]),
    )


__all__ = ["SqlLedgerQueries"]
