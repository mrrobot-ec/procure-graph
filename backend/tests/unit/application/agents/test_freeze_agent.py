"""freeze_agent: mission-scoped quarantine — the org grant survives."""

import pytest

from procuregraph.application.agents.freeze_agent import FreezeAgent, FreezeAgentCommand
from procuregraph.domain.agents.events import AgentFrozen, SpendGrantRevoked
from procuregraph.domain.agents.status import AgentStatus
from tests.unit.application.conftest import AGENT, MISSION, SeededMission
from tests.unit.application.fakes import (
    FIXED_INSTANT,
    FixedClock,
    RecordingPublisher,
    Stores,
    uow_factory,
)


def make_handler(stores: Stores) -> tuple[FreezeAgent, RecordingPublisher]:
    publisher = RecordingPublisher()
    handler = FreezeAgent(uow=uow_factory(stores), clock=FixedClock(), publisher=publisher)
    return handler, publisher


def command() -> FreezeAgentCommand:
    return FreezeAgentCommand(agent_id=AGENT, mission_id=MISSION, reason="security_block")


async def test_freezing_revokes_the_mission_grant_only(
    stores: Stores, mission: SeededMission
) -> None:
    handler, publisher = make_handler(stores)
    result = await handler.execute(command())
    assert result.frozen
    assert result.grant_revoked
    assert mission.agent.status is AgentStatus.FROZEN
    assert mission.mission_grant.revoked_at == FIXED_INSTANT
    assert mission.org_grant.is_active
    assert stores.ledger_types(MISSION) == ["agent.frozen"]
    assert [type(e) for e in publisher.published] == [AgentFrozen, SpendGrantRevoked]


async def test_freezing_without_a_mission_grant_still_freezes_the_agent(
    stores: Stores, mission: SeededMission
) -> None:
    del stores.grants[mission.mission_grant.id]
    handler, publisher = make_handler(stores)
    result = await handler.execute(command())
    assert result.frozen
    assert not result.grant_revoked
    assert [type(e) for e in publisher.published] == [AgentFrozen]


@pytest.mark.usefixtures("mission")
async def test_replaying_a_freeze_is_a_no_op(stores: Stores) -> None:
    handler, publisher = make_handler(stores)
    await handler.execute(command())
    result = await handler.execute(command())
    assert result.replayed
    assert len(publisher.published) == 2
    assert len(stores.ledger_types(MISSION)) == 1
