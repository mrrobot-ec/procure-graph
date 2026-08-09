"""compile_mandate: transcription → validated mandate → journalized pool funding."""

from procuregraph.application.procurement.compile_mandate import (
    CompileMandate,
    CompileMandateCommand,
)
from procuregraph.domain.budget.postings import JournalReason
from procuregraph.domain.evidence.ledger import verify_chain
from procuregraph.domain.mandate.events import MandateCompiled, PoolsFunded
from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.domain.shared.money import Money
from tests.unit.application.conftest import (
    MISSION,
    clarification_envelope,
    demo_envelope,
)
from tests.unit.application.fakes import (
    FakeMandateCompiler,
    FixedClock,
    RecordingPublisher,
    SequentialIds,
    Stores,
    uow_factory,
)


def make_handler(
    stores: Stores, envelope: dict[str, object]
) -> tuple[CompileMandate, RecordingPublisher]:
    publisher = RecordingPublisher()
    handler = CompileMandate(
        uow=uow_factory(stores),
        compiler=FakeMandateCompiler(envelope),
        ids=SequentialIds(),
        clock=FixedClock(),
        publisher=publisher,
    )
    return handler, publisher


def command() -> CompileMandateCommand:
    return CompileMandateCommand(
        mission_id=MISSION,
        nl_request="Process 1,000 multilingual support tickets ...",
    )


class TestHappyPath:
    async def test_the_demo_mandate_compiles_activates_and_funds_pools(
        self, stores: Stores
    ) -> None:
        handler, publisher = make_handler(stores, demo_envelope())
        result = await handler.execute(command())
        assert result.compiled
        assert result.budget == Money(2000, "USD")
        mandate = stores.mandates[MISSION]
        assert mandate.status is MandateStatus.ACTIVE
        allocations = [e for e in stores.journals if e.reason is JournalReason.ALLOCATE]
        assert len(allocations) == 3
        pools = list(stores.pools.values())
        assert sum(p.allocated.amount_minor for p in pools) == 2000
        assert stores.ledger_types(MISSION) == [
            "mission.created",
            "mission.started",
            "pool.allocated",
            "pool.allocated",
            "pool.allocated",
        ]
        verify_chain(stores.chained_events[MISSION])
        assert [type(e) for e in publisher.published] == [MandateCompiled, PoolsFunded]

    async def test_a_zero_pool_is_opened_but_not_journalized(self, stores: Stores) -> None:
        handler, _ = make_handler(stores, demo_envelope(pool_contingency_minor=0))
        await handler.execute(command())
        allocations = [e for e in stores.journals if e.reason is JournalReason.ALLOCATE]
        assert len(allocations) == 2
        assert len(stores.pools) == 3


class TestRejection:
    async def test_an_invalid_transcription_reports_problems_and_persists_nothing(
        self, stores: Stores
    ) -> None:
        handler, publisher = make_handler(stores, demo_envelope(quantity=0))
        result = await handler.execute(command())
        assert not result.compiled
        assert result.problems == ("quantity: must be an integer >= 1",)
        assert stores.mandates == {}
        assert stores.journals == []
        assert publisher.published == []

    async def test_over_allocated_pools_are_refused(self, stores: Stores) -> None:
        handler, _ = make_handler(stores, demo_envelope(pool_purchase_minor=1901))
        result = await handler.execute(command())
        assert not result.compiled
        assert "exceed" in result.problems[0]
        assert stores.mandates == {}


class TestEnvelopeUnwrapping:
    """Integration report §6: the envelope is unwrapped, never compiled as-is."""

    async def test_a_clarification_envelope_reports_its_own_gaps(self, stores: Stores) -> None:
        handler, publisher = make_handler(
            stores,
            clarification_envelope(
                missing_fields=["total_budget_minor"], ambiguities=["'soon' is not a deadline"]
            ),
        )
        result = await handler.execute(command())
        assert not result.compiled
        assert result.problems == (
            "missing_field: total_budget_minor",
            "ambiguity: 'soon' is not a deadline",
        )
        assert stores.mandates == {}
        assert stores.journals == []
        assert publisher.published == []

    async def test_a_silent_clarification_still_names_the_missing_contract(
        self, stores: Stores
    ) -> None:
        handler, _ = make_handler(stores, clarification_envelope())
        result = await handler.execute(command())
        assert not result.compiled
        assert result.problems == (
            "mandate: the request could not be transcribed into an outcome contract",
        )

    async def test_an_envelope_shaped_mandate_is_not_read_as_the_mandate(
        self, stores: Stores
    ) -> None:
        # The regression itself: the whole envelope reaching compile_from produced
        # eleven invented "must be …" problems and a 422 on every POST /missions.
        handler, _ = make_handler(stores, {"mandate": demo_envelope()})
        result = await handler.execute(command())
        assert not result.compiled
        assert len(result.problems) > 1
        assert stores.mandates == {}


class TestReplay:
    async def test_a_duplicate_command_is_a_no_op(self, stores: Stores) -> None:
        handler, _ = make_handler(stores, demo_envelope())
        await handler.execute(command())
        journals_before = len(stores.journals)
        result = await handler.execute(command())
        assert result.replayed
        assert result.compiled
        assert len(stores.journals) == journals_before
        assert len(stores.pools) == 3
