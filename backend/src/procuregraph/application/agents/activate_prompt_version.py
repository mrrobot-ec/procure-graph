"""activate_prompt_version: gates at 100% + determinism 5/5, or no activation."""

from __future__ import annotations

from dataclasses import dataclass

from procuregraph.application.ports.eval_reports import EvalReport
from procuregraph.application.ports.event_publisher import EventPublisher
from procuregraph.application.ports.unit_of_work import UnitOfWorkFactory
from procuregraph.domain.agents.events import AgentActivated, PromptVersionGated
from procuregraph.domain.agents.status import AgentStatus
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.ids import AgentId, PromptVersionId

DETERMINISM_REQUIRED = 5


@dataclass(frozen=True)
class ActivatePromptVersionCommand:
    agent_id: AgentId
    prompt_version_id: PromptVersionId


@dataclass(frozen=True)
class ActivatePromptVersionResult:
    activated: bool
    failed_gates: tuple[str, ...] = ()
    replayed: bool = False


@dataclass(frozen=True)
class ActivatePromptVersion:
    """Every gate metric at 1.0 and determinism 5/5 — a single unified threshold."""

    uow: UnitOfWorkFactory
    clock: Clock
    publisher: EventPublisher

    async def execute(self, command: ActivatePromptVersionCommand) -> ActivatePromptVersionResult:
        reactivated = False
        async with self.uow() as uow:
            agent = await uow.agents.get_for_update(command.agent_id)
            prompt = await uow.prompt_versions.get(command.prompt_version_id)
            if prompt.is_gated and agent.active_prompt_version_id == prompt.id:
                if agent.status is not AgentStatus.FROZEN:
                    return ActivatePromptVersionResult(activated=True, replayed=True)
                # Re-submitting the already-gated active prompt is the explicit
                # human reactivation path after a security freeze.  No prompt
                # gate is re-emitted because that immutable evidence already
                # exists; only the agent activation is new.
                agent.reactivate()
                reactivated = True
            else:
                report = await uow.prompt_versions.eval_report(command.prompt_version_id)
                failed = _failed_gates(report)
                if failed:
                    return ActivatePromptVersionResult(activated=False, failed_gates=failed)
                gated = prompt.gate(self.clock.now())
                await uow.prompt_versions.replace(gated)
                agent.activate(gated)
            await uow.commit()
        activated_event = AgentActivated(command.agent_id, command.prompt_version_id)
        await self.publisher.publish(
            (activated_event,)
            if reactivated
            else (PromptVersionGated(command.agent_id, command.prompt_version_id), activated_event)
        )
        return ActivatePromptVersionResult(activated=True)


def _failed_gates(report: EvalReport | None) -> tuple[str, ...]:
    if report is None:
        return ("no_eval_report",)
    failed = tuple(
        f"metric:{name}" for name, value in sorted(report.metrics.items()) if value != 1.0
    )
    if not report.metrics:
        failed = (*failed, "no_metrics")
    if (
        report.determinism_runs != DETERMINISM_REQUIRED
        or report.determinism_passes != DETERMINISM_REQUIRED
    ):
        failed = (*failed, "determinism")
    return failed
