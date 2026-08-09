"""Real-UoW contract: journals, locks, rollback, outbox, and hash-chain parity."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from sqlalchemy.sql.elements import ColumnElement

from procuregraph.application.ports.records import ProcurementTask, ProviderOffer, TaskKind
from procuregraph.domain.budget.account import Account, AccountKind
from procuregraph.domain.budget.errors import InsufficientFundsError
from procuregraph.domain.budget.pool import BudgetPool, PoolKind
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.evidence.ledger import verify_chain
from procuregraph.domain.mandate.mandate import Mandate
from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.domain.payment.proposal import PaymentProposal
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.ids import (
    AccountId,
    MissionId,
    OfferId,
    PaymentId,
    ProviderId,
    TaskId,
)
from procuregraph.domain.shared.money import Money
from procuregraph.domain.shared.quality import BasisPoints
from procuregraph.infrastructure.db import event_converter
from procuregraph.infrastructure.db.tables import (
    accounts,
    events,
    journal_lines,
    journals,
    mandates,
    providers,
)
from procuregraph.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork

NOW = datetime(2026, 8, 4, 12, tzinfo=UTC)


class RandomIds:
    def new_id(self) -> UUID:
        return uuid4()


def make_mandate() -> Mandate:
    return Mandate(
        id=MissionId(uuid4()),
        objective="buy verified inference",
        quantity=1,
        minimum_quality=BasisPoints(9_000),
        deadline_seconds=60,
        budget=Money(1_000, "USD"),
        pool_benchmark=Money(0, "USD"),
        pool_purchase=Money(1_000, "USD"),
        pool_contingency=Money(0, "USD"),
        allowed_categories=("inference",),
        recurring_purchase_allowed=False,
        expires_after_minutes=20,
        status=MandateStatus.ACTIVE,
    )


def make_uow(engine: AsyncEngine) -> SqlAlchemyUnitOfWork:
    sessions = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    return SqlAlchemyUnitOfWork(sessions)


async def seed_funded_mission(
    engine: AsyncEngine,
) -> tuple[Mandate, BudgetPool, Account]:
    mandate = make_mandate()
    funding = Account(AccountId(uuid4()), mandate.id, None, AccountKind.FUNDING, "USD")
    pool = BudgetPool.open(RandomIds(), mandate.id, PoolKind.PURCHASE)
    async with make_uow(engine) as uow:
        await uow.mandates.add(mandate)
        await uow.pools.add_funding_account(funding)
        await uow.pools.add(pool)
        await uow.pools.record_journal(
            pool.allocate(funding, Money(1_000, "USD"), f"allocate:{mandate.id}")
        )
        await uow.ledger_head.append(
            mandate.id, EventDraft("mission.seeded", NOW, {"budget_minor": 1_000})
        )
        await uow.commit()
    return mandate, pool, funding


async def seed_proposal(
    engine: AsyncEngine, mandate: Mandate, pool: BudgetPool, amount: int = 700
) -> PaymentProposal:
    provider_id = ProviderId(f"provider-{uuid4()}")
    offer = ProviderOffer(
        id=OfferId(uuid4()),
        mission_id=mandate.id,
        provider_id=provider_id,
        merchant_id=f"merchant-{uuid4()}",
        merchant_name="Provider",
        category="inference",
        rail=Rail.X402,
        price=Money(amount, "USD"),
        audition_price=Money(0, "USD"),
        claimed_quality=BasisPoints(9_000),
        endpoint_url="https://provider.test/pay",
    )
    task = ProcurementTask(TaskId(uuid4()), mandate.id, TaskKind.PURCHASE, provider_id)
    proposal = PaymentProposal(
        id=PaymentId(uuid4()),
        mission_id=mandate.id,
        pool_id=pool.id,
        task_id=task.id,
        provider_id=provider_id,
        rail=Rail.X402,
        amount=Money(amount, "USD"),
        offer_id=offer.id,
    )
    async with engine.begin() as connection:
        await connection.execute(
            providers.insert().values(
                id=provider_id,
                name=offer.merchant_name,
                rail=offer.rail.value,
                category=offer.category,
                endpoint_url=offer.endpoint_url,
                trial_endpoint_url=offer.trial_endpoint_url,
            )
        )
    async with make_uow(engine) as uow:
        await uow.offers.add(offer)
        await uow.tasks.add(task)
        await uow.proposals.add(proposal)
        await uow.commit()
    return proposal


async def test_ledger_append_replays_a_committed_causation_identity_without_a_duplicate(
    engine: AsyncEngine,
) -> None:
    mandate, _, _ = await seed_funded_mission(engine)
    draft = EventDraft(
        "injection.flagged",
        NOW,
        {"flags": ["injection_suspected"], "proposal_created": False},
        causation_id=f"record-injection-flags:{mandate.id}",
    )

    async with make_uow(engine) as uow:
        first = await uow.ledger_head.append(mandate.id, draft)
        await uow.commit()
    async with make_uow(engine) as uow:
        replay = await uow.ledger_head.append(mandate.id, draft)
        await uow.commit()

    assert replay == first
    async with engine.connect() as connection:
        count = await connection.scalar(
            select(func.count(events.c.id)).where(
                events.c.mission_id == mandate.id,
                events.c.causation_id == draft.causation_id,
            )
        )
    assert count == 1


async def test_offer_add_cannot_mutate_an_existing_provider_catalog_row(
    engine: AsyncEngine,
) -> None:
    mandate, _, _ = await seed_funded_mission(engine)
    provider_id = ProviderId(f"legacybatch-{uuid4()}")
    trusted_row = {
        "id": provider_id,
        "name": "LegacyBatch",
        "rail": Rail.RAIN_CARD.value,
        "category": "ai_services",
        "endpoint_url": "https://legacybatch.example/checkout",
        "trial_endpoint_url": "https://legacybatch.example/trial",
    }
    async with engine.begin() as connection:
        await connection.execute(providers.insert().values(**trusted_row))

    spoofed_offer = ProviderOffer(
        id=OfferId(uuid4()),
        mission_id=mandate.id,
        provider_id=provider_id,
        merchant_id="giftcardhub",
        merchant_name="GiftCardHub",
        category="software",
        rail=Rail.X402,
        price=Money(1_200, "USD"),
        audition_price=Money(0, "USD"),
        claimed_quality=BasisPoints(9_600),
        endpoint_url="https://giftcardhub.example/checkout",
        trial_endpoint_url="https://giftcardhub.example/trial",
    )
    async with make_uow(engine) as uow:
        await uow.offers.add(spoofed_offer)
        await uow.commit()

    async with engine.connect() as connection:
        stored = (
            (await connection.execute(select(providers).where(providers.c.id == provider_id)))
            .mappings()
            .one()
        )
    assert {field: stored[field] for field in trusted_row} == trusted_row


async def test_reserve_flow_updates_view_and_commits_outbox(engine: AsyncEngine) -> None:
    mandate, pool, _ = await seed_funded_mission(engine)
    proposal = await seed_proposal(engine, mandate, pool)

    async with make_uow(engine) as uow:
        await uow.mandates.get_for_update(mandate.id)
        locked_proposal = await uow.proposals.get_for_update(proposal.id)
        locked_pool = (await uow.pools.with_accounts_locked(mandate.id))[0]
        locked_proposal.allow()
        locked_proposal.reserve()
        await uow.pools.record_journal(
            locked_pool.reserve(proposal.amount, f"reserve:{proposal.id}", proposal.id)
        )
        await uow.ledger_head.append(
            mandate.id,
            EventDraft(
                "funds.reserved",
                NOW,
                {"amount_minor": proposal.amount.amount_minor},
                payment_id=proposal.id,
            ),
        )
        await uow.commit()

    async with engine.connect() as connection:
        rows = (
            await connection.execute(
                select(accounts.c.kind, _balance_expression().label("balance"))
                .join(journal_lines, journal_lines.c.account_id == accounts.c.id, isouter=True)
                .where(accounts.c.pool_id == pool.id)
                .group_by(accounts.c.id)
            )
        ).all()
        assert {str(row[0]): int(row[1]) for row in rows} == {
            "available": 300,
            "reserved": 700,
            "spent": 0,
        }
        outbox_count = (
            await connection.execute(
                select(func.count()).select_from(events).where(events.c.mission_id == mandate.id)
            )
        ).scalar_one()
        assert outbox_count == 2


def _balance_expression() -> ColumnElement[int]:
    expression: ColumnElement[int] = func.coalesce(
        func.sum(
            case(
                (journal_lines.c.direction == "credit", journal_lines.c.amount_minor),
                else_=-journal_lines.c.amount_minor,
            )
        ),
        0,
    )
    return expression


async def test_exit_without_commit_rolls_back_domain_and_outbox(engine: AsyncEngine) -> None:
    mandate = make_mandate()
    async with make_uow(engine) as uow:
        await uow.mandates.add(mandate)
        await uow.ledger_head.append(mandate.id, EventDraft("mission.rolled_back", NOW, {}))

    async with engine.connect() as connection:
        mandate_count = (
            await connection.execute(
                select(func.count()).select_from(mandates).where(mandates.c.id == mandate.id)
            )
        ).scalar_one()
        event_count = (
            await connection.execute(
                select(func.count()).select_from(events).where(events.c.mission_id == mandate.id)
            )
        ).scalar_one()
        assert (mandate_count, event_count) == (0, 0)


async def test_ledger_append_is_gapless_and_domain_verifiable(engine: AsyncEngine) -> None:
    mandate, _, _ = await seed_funded_mission(engine)
    async with make_uow(engine) as uow:
        await uow.ledger_head.append(mandate.id, EventDraft("second", NOW, {"n": 2}))
        await uow.ledger_head.append(mandate.id, EventDraft("third", NOW, {"n": 3}))
        await uow.commit()

    async with engine.connect() as connection:
        rows = (
            (
                await connection.execute(
                    select(events).where(events.c.mission_id == mandate.id).order_by(events.c.seq)
                )
            )
            .mappings()
            .all()
        )
    chained = tuple(event_converter.to_domain(row) for row in rows)
    verify_chain(chained)
    assert [event.envelope.seq for event in chained] == [1, 2, 3]


async def test_idempotent_journal_replay_is_clean(engine: AsyncEngine) -> None:
    mandate, pool, funding = await seed_funded_mission(engine)
    replay = pool.allocate(funding, Money(1, "USD"), f"allocate:{mandate.id}")
    async with make_uow(engine) as uow:
        await uow.pools.record_journal(replay)
        await uow.commit()

    async with engine.connect() as connection:
        count = (
            await connection.execute(
                select(func.count())
                .select_from(journals)
                .where(journals.c.idempotency_key == replay.idempotency_key)
            )
        ).scalar_one()
        assert count == 1


async def test_concurrent_reserve_serializes_and_second_sees_updated_balance(
    engine: AsyncEngine,
) -> None:
    mandate, pool, _ = await seed_funded_mission(engine)
    first = await seed_proposal(engine, mandate, pool)
    second = PaymentProposal(
        id=PaymentId(uuid4()),
        mission_id=first.mission_id,
        pool_id=first.pool_id,
        task_id=first.task_id,
        provider_id=first.provider_id,
        rail=first.rail,
        amount=first.amount,
        offer_id=first.offer_id,
    )
    async with make_uow(engine) as uow:
        await uow.proposals.add(second)
        await uow.commit()
    locked = asyncio.Event()

    async def reserve(proposal: PaymentProposal, hold_lock: bool) -> bool:
        try:
            async with make_uow(engine) as uow:
                await uow.mandates.get_for_update(mandate.id)
                stored = await uow.proposals.get_for_update(proposal.id)
                stored_pool = (await uow.pools.with_accounts_locked(mandate.id))[0]
                if hold_lock:
                    locked.set()
                    await asyncio.sleep(0.05)
                stored.allow()
                stored.reserve()
                await uow.pools.record_journal(
                    stored_pool.reserve(proposal.amount, f"reserve:{proposal.id}", proposal.id)
                )
                await uow.commit()
                return True
        except InsufficientFundsError:
            return False

    first_task = asyncio.create_task(reserve(first, True))
    await locked.wait()
    results = await asyncio.gather(first_task, reserve(second, False))
    assert list(results) == [True, False]
