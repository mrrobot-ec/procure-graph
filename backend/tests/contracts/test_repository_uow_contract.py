"""One observable agent-repository contract, unchanged for fake and SQL UoWs."""

from collections.abc import Callable
from uuid import uuid4

import pytest

from procuregraph.application.ports.unit_of_work import UnitOfWork
from procuregraph.domain.agents.definition import AgentDefinition
from procuregraph.domain.agents.status import AgentStatus
from procuregraph.domain.shared.ids import AgentId


async def test_agent_repository_round_trip_and_tracked_update(
    contract_uow_factory: Callable[[], UnitOfWork],
) -> None:
    agent = AgentDefinition(
        id=AgentId(uuid4()),
        name=f"contract-agent-{uuid4()}",
        description="shared repository contract",
        rules=("never hold credentials",),
    )

    async with contract_uow_factory() as transaction:
        assert await transaction.agents.by_name(agent.name) is None
        await transaction.agents.add(agent)
        await transaction.commit()

    async with contract_uow_factory() as transaction:
        stored = await transaction.agents.get(agent.id)
        by_name = await transaction.agents.by_name(agent.name)
        assert (stored.name, stored.description, stored.rules) == (
            agent.name,
            agent.description,
            agent.rules,
        )
        assert by_name is not None and by_name.id == agent.id
        tracked = await transaction.agents.get_for_update(agent.id)
        tracked.begin_evaluation()
        await transaction.commit()

    async with contract_uow_factory() as transaction:
        assert (await transaction.agents.get(agent.id)).status is AgentStatus.EVALUATING


async def test_agent_repository_missing_identity_is_consistently_keyed(
    contract_uow_factory: Callable[[], UnitOfWork],
) -> None:
    async with contract_uow_factory() as transaction:
        with pytest.raises(KeyError):
            await transaction.agents.get(AgentId(uuid4()))
