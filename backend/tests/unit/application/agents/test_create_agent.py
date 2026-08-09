"""create_agent: a draft agent with zero spend capability; duplicate names replay."""

from procuregraph.application.agents.create_agent import CreateAgent, CreateAgentCommand
from procuregraph.domain.agents.events import AgentCreated
from procuregraph.domain.agents.status import AgentStatus
from tests.unit.application.fakes import (
    RecordingPublisher,
    SequentialIds,
    Stores,
    uow_factory,
)


def make_handler(stores: Stores) -> tuple[CreateAgent, RecordingPublisher]:
    publisher = RecordingPublisher()
    handler = CreateAgent(uow=uow_factory(stores), ids=SequentialIds(), publisher=publisher)
    return handler, publisher


def command() -> CreateAgentCommand:
    return CreateAgentCommand(
        name="translation-buyer",
        description="buys translation under mandate",
        rules=("prefer measured evidence",),
    )


async def test_a_new_agent_starts_draft_with_no_grants(stores: Stores) -> None:
    handler, publisher = make_handler(stores)
    result = await handler.execute(command())
    agent = stores.agents[result.agent_id]
    assert agent.status is AgentStatus.DRAFT
    assert agent.active_prompt_version_id is None
    assert stores.grants == {}
    assert isinstance(publisher.published[0], AgentCreated)


async def test_a_duplicate_name_replays_the_existing_agent(stores: Stores) -> None:
    handler, publisher = make_handler(stores)
    first = await handler.execute(command())
    second = await handler.execute(command())
    assert second.replayed
    assert second.agent_id == first.agent_id
    assert len(stores.agents) == 1
    assert len(publisher.published) == 1
