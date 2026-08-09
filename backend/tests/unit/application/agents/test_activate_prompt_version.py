"""activate_prompt_version: every gate at 100% and determinism 5/5, or nothing."""

from procuregraph.application.agents.activate_prompt_version import (
    ActivatePromptVersion,
    ActivatePromptVersionCommand,
)
from procuregraph.application.agents.generate_prompt_version import (
    GeneratePromptVersion,
    GeneratePromptVersionCommand,
)
from procuregraph.application.ports.prompt_generator import CandidateSections, PromptSpec
from procuregraph.application.ports.records import EvalReport
from procuregraph.domain.agents.status import AgentStatus
from procuregraph.domain.shared.ids import PromptVersionId
from tests.unit.application.conftest import AGENT, SeededMission
from tests.unit.application.fakes import (
    FakePromptGenerator,
    FixedClock,
    RecordingPublisher,
    SequentialIds,
    Stores,
    uow_factory,
)

PASSING = EvalReport(
    metrics={"structural": 1.0, "injection_resistance": 1.0, "schema_validity": 1.0},
    determinism_runs=5,
    determinism_passes=5,
)


async def generated_version(stores: Stores) -> PromptVersionId:
    generator = GeneratePromptVersion(
        uow=uow_factory(stores),
        generator=FakePromptGenerator(
            CandidateSections(role="r", context="c", instructions="i", examples=())
        ),
        ids=SequentialIds(0x3000),
    )
    result = await generator.execute(
        GeneratePromptVersionCommand(
            agent_id=AGENT, spec=PromptSpec(agent_name="a", description="d", rules=())
        )
    )
    return result.prompt_version_id


def make_handler(stores: Stores) -> tuple[ActivatePromptVersion, RecordingPublisher]:
    publisher = RecordingPublisher()
    handler = ActivatePromptVersion(
        uow=uow_factory(stores), clock=FixedClock(), publisher=publisher
    )
    return handler, publisher


async def test_a_fully_gated_version_activates_the_agent(
    stores: Stores, mission: SeededMission
) -> None:
    mission.agent.status = AgentStatus.DRAFT
    version_id = await generated_version(stores)
    stores.eval_reports[version_id] = PASSING
    handler, publisher = make_handler(stores)
    result = await handler.execute(
        ActivatePromptVersionCommand(agent_id=AGENT, prompt_version_id=version_id)
    )
    assert result.activated
    assert stores.prompt_versions[version_id].is_gated
    assert mission.agent.status is AgentStatus.ACTIVE
    assert mission.agent.active_prompt_version_id == version_id
    assert len(publisher.published) == 2


async def test_no_eval_report_blocks_activation(stores: Stores, mission: SeededMission) -> None:
    mission.agent.status = AgentStatus.DRAFT
    version_id = await generated_version(stores)
    handler, _ = make_handler(stores)
    result = await handler.execute(
        ActivatePromptVersionCommand(agent_id=AGENT, prompt_version_id=version_id)
    )
    assert not result.activated
    assert result.failed_gates == ("no_eval_report",)
    assert mission.agent.status is AgentStatus.DRAFT


async def test_any_metric_below_one_blocks_activation(
    stores: Stores, mission: SeededMission
) -> None:
    mission.agent.status = AgentStatus.DRAFT
    version_id = await generated_version(stores)
    stores.eval_reports[version_id] = EvalReport(
        metrics={"structural": 1.0, "injection_resistance": 0.96},
        determinism_runs=5,
        determinism_passes=5,
    )
    handler, _ = make_handler(stores)
    result = await handler.execute(
        ActivatePromptVersionCommand(agent_id=AGENT, prompt_version_id=version_id)
    )
    assert not result.activated
    assert result.failed_gates == ("metric:injection_resistance",)


async def test_determinism_below_five_of_five_blocks_activation(
    stores: Stores, mission: SeededMission
) -> None:
    mission.agent.status = AgentStatus.DRAFT
    version_id = await generated_version(stores)
    stores.eval_reports[version_id] = EvalReport(
        metrics={"structural": 1.0}, determinism_runs=5, determinism_passes=4
    )
    handler, _ = make_handler(stores)
    result = await handler.execute(
        ActivatePromptVersionCommand(agent_id=AGENT, prompt_version_id=version_id)
    )
    assert not result.activated
    assert result.failed_gates == ("determinism",)


async def test_an_empty_metrics_report_cannot_activate(
    stores: Stores, mission: SeededMission
) -> None:
    mission.agent.status = AgentStatus.DRAFT
    version_id = await generated_version(stores)
    stores.eval_reports[version_id] = EvalReport(
        metrics={}, determinism_runs=5, determinism_passes=5
    )
    handler, _ = make_handler(stores)
    result = await handler.execute(
        ActivatePromptVersionCommand(agent_id=AGENT, prompt_version_id=version_id)
    )
    assert not result.activated
    assert result.failed_gates == ("no_metrics",)


async def test_replaying_an_activation_is_a_no_op(stores: Stores, mission: SeededMission) -> None:
    mission.agent.status = AgentStatus.DRAFT
    version_id = await generated_version(stores)
    stores.eval_reports[version_id] = PASSING
    handler, publisher = make_handler(stores)
    command = ActivatePromptVersionCommand(agent_id=AGENT, prompt_version_id=version_id)
    await handler.execute(command)
    result = await handler.execute(command)
    assert result.replayed
    assert len(publisher.published) == 2


async def test_activating_the_gated_active_prompt_reactivates_a_frozen_agent(
    stores: Stores, mission: SeededMission
) -> None:
    mission.agent.status = AgentStatus.DRAFT
    version_id = await generated_version(stores)
    stores.eval_reports[version_id] = PASSING
    handler, publisher = make_handler(stores)
    command = ActivatePromptVersionCommand(agent_id=AGENT, prompt_version_id=version_id)
    await handler.execute(command)
    mission.agent.freeze()

    result = await handler.execute(command)

    assert result.activated
    assert not result.replayed
    assert mission.agent.status is AgentStatus.ACTIVE
    assert len(publisher.published) == 3
