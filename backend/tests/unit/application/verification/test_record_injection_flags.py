"""record_injection_flags: flags become a ledger fact, never a proposal."""

import pytest

from procuregraph.application.verification.record_injection_flags import (
    RecordInjectionFlags,
    RecordInjectionFlagsCommand,
    injection_flags_command_id,
)
from tests.unit.application.conftest import MISSION
from tests.unit.application.fakes import FixedClock, Stores, uow_factory


def make_handler(stores: Stores) -> RecordInjectionFlags:
    return RecordInjectionFlags(uow=uow_factory(stores), clock=FixedClock())


def command(flags: tuple[str, ...]) -> RecordInjectionFlagsCommand:
    return RecordInjectionFlagsCommand(
        mission_id=MISSION,
        flags=flags,
        command_id=injection_flags_command_id(MISSION),
    )


@pytest.mark.usefixtures("mission")
async def test_flags_are_ledgered_with_machine_readable_payload(stores: Stores) -> None:
    result = await make_handler(stores).execute(
        command(("injection_suspected", "unexpected_instruction"))
    )
    assert result.recorded
    (event,) = stores.chained_events[MISSION]
    assert event.envelope.event_type == "injection.flagged"
    assert event.envelope.causation_id == f"record-injection-flags:{MISSION}"
    assert event.envelope.payload == {
        "flags": ["injection_suspected", "unexpected_instruction"],
        "count": 2,
        # The "no proposal exists" half of the stage-one claim, in the row itself.
        "proposal_created": False,
    }
    assert stores.proposals == {}


@pytest.mark.usefixtures("mission")
async def test_no_flags_means_no_ledger_noise(stores: Stores) -> None:
    result = await make_handler(stores).execute(command(()))
    assert not result.recorded
    assert stores.chained_events == {}


@pytest.mark.usefixtures("mission")
async def test_replaying_the_same_durable_command_does_not_duplicate_the_event(
    stores: Stores,
) -> None:
    handler = make_handler(stores)
    durable_command = command(("injection_suspected",))

    first = await handler.execute(durable_command)
    replay = await handler.execute(durable_command)

    assert first.recorded and replay.recorded
    assert stores.ledger_types(MISSION) == ["injection.flagged"]
