"""PostgreSQL proves inbox dedup and attempt transition share durable state."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from procuregraph.application.payment.compensate import Compensate
from procuregraph.application.payment.confirm_settlement import ConfirmSettlement
from procuregraph.application.payment.execute_payment import ExecutePayment
from procuregraph.application.payment.process_rain_webhook import ProcessRainWebhook
from procuregraph.application.payment.reconcile_rail_status import ReconcileRailStatus
from procuregraph.application.ports.card_rollback import (
    CardRollbackQuery,
    CardRollbackRequest,
    CardRollbackResult,
    CardRollbackState,
)
from procuregraph.application.ports.card_transactions_query import CardAuthStatus
from procuregraph.application.ports.payment_rails import (
    ExecuteRailRequest,
    PaymentRailCatalog,
    QueryRailRequest,
    RailExecutionResult,
    RailSettlementReport,
    SettlementEvidence,
)
from procuregraph.application.ports.rain_webhook_verifier import (
    WebhookAttemptTransition,
    WebhookEvent,
)
from procuregraph.application.ports.webhook_inbox import InboxDisposition
from procuregraph.application.ports.x402_payment import PaymentFailure
from procuregraph.application.ports.x402_status import SettlementStatus
from procuregraph.domain.payment.credential import CredentialState
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.infrastructure.db.tables import payment_attempts, rain_webhook_events
from procuregraph.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork
from procuregraph.infrastructure.db.webhook_inbox import PostgresWebhookInbox
from procuregraph.infrastructure.jobs.payment_recovery import (
    PaymentRecoveryServices,
    PaymentRecoveryWorker,
)
from procuregraph.infrastructure.seeds.clock import SystemClock
from procuregraph.infrastructure.seeds.null_publisher import NullEventPublisher
from tests.integration.db.seeding import post_journal, seed_mission, seed_proposal
from tests.unit.application.fakes import SequentialIds


@dataclass
class SettledRainRail:
    rail: Rail = Rail.RAIN_CARD
    preparation: None = None

    async def execute(self, request: ExecuteRailRequest) -> RailExecutionResult | PaymentFailure:
        del request
        return RailExecutionResult("auth-late")

    async def query(self, request: QueryRailRequest) -> RailSettlementReport:
        del request
        return RailSettlementReport(SettlementStatus.SETTLED, "auth-late", 1_200, "legacybatch")

    async def recover_provider_response(
        self, request: ExecuteRailRequest, external_ref: str
    ) -> None:
        del request, external_ref

    def settlement_evidence(self, rail_ref: str, explorer_url: str | None) -> SettlementEvidence:
        del explorer_url
        return SettlementEvidence(rail_ref, None, None)

    def audition_evidence_class(self, trial_endpoint_url: object) -> EvidenceClass | None:
        del trial_endpoint_url
        return EvidenceClass.MEASURED_PRODUCTION


class CardLifecycle:
    def __init__(self) -> None:
        self.state = CredentialState.LOCKED
        self.retire_calls = 0

    async def card_state(self, card_ref: str) -> CredentialState:
        del card_ref
        return self.state

    async def freeze_card(self, card_ref: str, idempotency_key: str) -> None:
        del card_ref, idempotency_key
        self.state = CredentialState.LOCKED

    async def retire_card(self, card_ref: str, idempotency_key: str) -> None:
        del card_ref, idempotency_key
        self.retire_calls += 1
        self.state = CredentialState.RETIRED

    async def inspect(self, query: CardRollbackQuery) -> CardRollbackResult:
        del query
        return CardRollbackResult(CardRollbackState.NOT_FOUND, None)

    async def reverse(self, request: CardRollbackRequest) -> CardRollbackResult:
        return CardRollbackResult(CardRollbackState.REVERSED, request.query.transaction_id)

    async def refund(self, request: CardRollbackRequest) -> CardRollbackResult:
        return CardRollbackResult(CardRollbackState.REFUNDED, request.query.transaction_id)


def event(event_id: str, payload_hash: str, card_ref: str | None = None) -> WebhookEvent:
    transition = None
    if card_ref is not None:
        transition = WebhookAttemptTransition(card_ref, f"auth-{event_id}", CardAuthStatus.PENDING)
    return WebhookEvent(
        event_id,
        "transaction/created",
        payload_hash,
        {"raw_body": "{}"},
        transition,
    )


async def test_inbox_deduplicates_and_retains_hash_mismatch_evidence(
    engine: AsyncEngine,
) -> None:
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    inbox = PostgresWebhookInbox(sessions, ProcessRainWebhook())
    event_id = f"wh-{uuid4()}"
    first = event(event_id, "a" * 64)

    assert (await inbox.claim(first)).disposition is InboxDisposition.ACCEPTED
    assert (await inbox.claim(first)).disposition is InboxDisposition.DUPLICATE
    mismatch = await inbox.claim(event(event_id, "b" * 64))
    assert mismatch.disposition is InboxDisposition.HASH_MISMATCH
    await inbox.record_security_event(event_id, mismatch.existing_hash or "", "b" * 64)

    async with engine.connect() as connection:
        row = (
            (
                await connection.execute(
                    select(rain_webhook_events).where(rain_webhook_events.c.event_id == event_id)
                )
            )
            .mappings()
            .one()
        )
    assert row["status"] == "processed"
    assert str(row["last_error"]).startswith("payload_hash_mismatch:")


async def test_transaction_event_monotonically_nudges_attempt_and_never_regresses(
    engine: AsyncEngine,
) -> None:
    async with engine.begin() as connection:
        proposal = await seed_proposal(connection, await seed_mission(connection))
        attempt_id = uuid4()
        card_ref = f"card-{uuid4()}"
        await connection.execute(
            text(
                "INSERT INTO payment_attempts"
                " (id, proposal_id, mission_id, idempotency_key, status, request_digest)"
                " VALUES (:id, :proposal, :mission, :key, 'submitted', 'digest')"
            ),
            {
                "id": attempt_id,
                "proposal": proposal.proposal_id,
                "mission": proposal.mission.mission_id,
                "key": f"attempt-{uuid4()}",
            },
        )
        await connection.execute(
            text(
                "INSERT INTO rail_operations"
                " (id, rail, operation_type, proposal_id, idempotency_key,"
                " request_digest, status, external_ref)"
                " VALUES (:id, 'rain', 'issue_card', :proposal, :key,"
                " 'digest', 'succeeded', :card_ref)"
            ),
            {
                "id": uuid4(),
                "proposal": proposal.proposal_id,
                "key": f"issue-{uuid4()}",
                "card_ref": card_ref,
            },
        )
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    inbox = PostgresWebhookInbox(sessions, ProcessRainWebhook())

    await inbox.claim(event(f"wh-{uuid4()}", "c" * 64, card_ref))
    async with engine.begin() as connection:
        status = await connection.scalar(
            select(payment_attempts.c.status).where(payment_attempts.c.id == attempt_id)
        )
        assert status == "reconciling"
        await connection.execute(
            payment_attempts.update()
            .where(payment_attempts.c.id == attempt_id)
            .values(status="confirmed")
        )

    await inbox.claim(event(f"wh-{uuid4()}", "d" * 64, card_ref))
    async with engine.connect() as connection:
        status = await connection.scalar(
            select(payment_attempts.c.status).where(payment_attempts.c.id == attempt_id)
        )
    assert status == "confirmed"


async def test_settlement_unknown_late_webhook_reconciles_to_confirmed_and_commits_journal(
    engine: AsyncEngine,
) -> None:
    attempt_id = uuid4()
    card_ref = f"card-{uuid4()}"
    agent_id = uuid4()
    grant_id = uuid4()
    credential_id = uuid4()
    submit_id = uuid4()
    async with engine.begin() as connection:
        mission = await seed_mission(connection)
        proposal = await seed_proposal(connection, mission)
        await post_journal(
            connection,
            mission,
            "allocate",
            [
                (mission.funding_account_id, "debit", mission.budget_minor),
                (mission.available_account_id, "credit", mission.budget_minor),
            ],
        )
        await post_journal(
            connection,
            mission,
            "reserve",
            [
                (mission.available_account_id, "debit", 1_200),
                (mission.reserved_account_id, "credit", 1_200),
            ],
            proposal.proposal_id,
        )
        await connection.execute(
            text("UPDATE payment_proposals SET state = 'executing' WHERE id = :proposal"),
            {"proposal": proposal.proposal_id},
        )
        await connection.execute(
            text(
                "INSERT INTO agent_definitions (id, name, description, status)"
                " VALUES (:id, :name, 'recovery agent', 'active')"
            ),
            {"id": agent_id, "name": f"agent-{agent_id}"},
        )
        await connection.execute(
            text(
                "INSERT INTO spend_grants"
                " (id, agent_id, mission_id, max_per_task_minor, granted_by)"
                " VALUES (:id, :agent, :mission, 5000, 'test')"
            ),
            {"id": grant_id, "agent": agent_id, "mission": mission.mission_id},
        )
        await connection.execute(
            text(
                "INSERT INTO payment_attempts"
                " (id, proposal_id, mission_id, idempotency_key, status, request_digest)"
                " VALUES (:id, :proposal, :mission, :key, 'settlement_unknown', 'digest')"
            ),
            {
                "id": attempt_id,
                "proposal": proposal.proposal_id,
                "mission": mission.mission_id,
                "key": f"attempt:{proposal.proposal_id}",
            },
        )
        await connection.execute(
            text(
                "INSERT INTO credentials"
                " (id, proposal_id, merchant_lock, limit_minor, expires_at, state)"
                " VALUES (:id, :proposal, 'legacybatch', 1200, :expires, 'locked')"
            ),
            {
                "id": credential_id,
                "proposal": proposal.proposal_id,
                "expires": datetime.now(UTC) + timedelta(minutes=20),
            },
        )
        await connection.execute(
            text(
                "INSERT INTO rail_operations"
                " (id, rail, operation_type, proposal_id, idempotency_key,"
                " request_digest, status, external_ref)"
                " VALUES (:id, 'rain', 'issue_card', :proposal, :key,"
                " 'digest', 'succeeded', :card_ref)"
            ),
            {
                "id": uuid4(),
                "proposal": proposal.proposal_id,
                "key": f"issue:{proposal.proposal_id}",
                "card_ref": card_ref,
            },
        )
        await connection.execute(
            text(
                "INSERT INTO rail_operations"
                " (id, rail, operation_type, proposal_id, attempt_id, idempotency_key,"
                " request_digest, status, owner, lease_expires_at, recovery_payload)"
                " VALUES (:id, 'rain', 'submit_payment', :proposal, :attempt, :key,"
                " 'digest', 'unknown', :owner, now() - interval '1 second',"
                " CAST(:payload AS jsonb))"
            ),
            {
                "id": submit_id,
                "proposal": proposal.proposal_id,
                "attempt": attempt_id,
                "key": f"attempt:{proposal.proposal_id}",
                "owner": uuid4(),
                "payload": "{}",
            },
        )

    sessions = async_sessionmaker(engine, expire_on_commit=False)
    inbox = PostgresWebhookInbox(sessions, ProcessRainWebhook())
    await inbox.claim(event(f"wh-{uuid4()}", "e" * 64, card_ref))
    clock = SystemClock()
    ids = SequentialIds(start=0xA000)
    publisher = NullEventPublisher()
    cards = CardLifecycle()
    catalog = PaymentRailCatalog((SettledRainRail(),))

    def uow() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(sessions)

    confirm = ConfirmSettlement(uow, cards, catalog, ids, clock, publisher)
    compensate = Compensate(uow, cards, ids, clock, publisher, cards)
    reconcile = ReconcileRailStatus(uow, catalog, confirm, compensate, ids, clock, publisher, cards)
    worker = PaymentRecoveryWorker(
        sessions,
        inbox,
        PaymentRecoveryServices(
            ExecutePayment(uow, catalog, ids, clock), confirm, compensate, reconcile
        ),
    )

    assert await worker.sweep_once() >= 1

    async with engine.connect() as connection:
        status = await connection.scalar(
            select(payment_attempts.c.status).where(payment_attempts.c.id == attempt_id)
        )
        commits = await connection.scalar(
            text(
                "SELECT count(*) FROM journals WHERE proposal_id = :proposal AND reason = 'commit'"
            ),
            {"proposal": proposal.proposal_id},
        )
        job_status = await connection.scalar(
            text("SELECT status FROM reconciliation_jobs WHERE attempt_id = :attempt"),
            {"attempt": attempt_id},
        )
    assert status == "confirmed"
    assert commits == 1
    assert job_status == "completed"
    assert cards.retire_calls == 1
