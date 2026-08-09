"""UnitOfWork: the fake satisfies the whole repository surface; ledger appends chain."""

from datetime import UTC, datetime

from procuregraph.application.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.evidence.ledger import verify_chain
from tests.unit.application.conftest import MISSION
from tests.unit.application.fakes import FakeUnitOfWork, Stores, uow_factory

INSTANT = datetime(2026, 8, 4, 12, 0, 0, tzinfo=UTC)


async def test_the_fake_satisfies_the_protocol_and_commits_are_logged(
    stores: Stores,
) -> None:
    factory: UnitOfWorkFactory = uow_factory(stores)
    async with factory() as uow:
        typed: UnitOfWork = uow
        await typed.commit()
    assert isinstance(uow, FakeUnitOfWork)
    assert stores.call_log == ["uow.commit"]
    await uow.rollback()
    assert stores.call_log == ["uow.commit", "uow.rollback"]


async def test_every_ledger_append_goes_through_the_domain_hash_chain(
    stores: Stores,
) -> None:
    factory = uow_factory(stores)
    async with factory() as uow:
        for n in range(3):
            await uow.ledger_head.append(
                MISSION,
                EventDraft(event_type="mandate_compiled", occurred_at=INSTANT, payload={"n": n}),
            )
    head = await uow.ledger_head.head(MISSION)
    assert head.last_seq == 3
    verify_chain(stores.chained_events[MISSION])
