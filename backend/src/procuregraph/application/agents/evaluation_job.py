"""EvaluateCandidate: the bounded background prompt-evaluation job (design/01 §8).

The agent moves draft→evaluating with progress events on the mission timeline;
the Tier-2 suite runs behind the CandidateEvaluator port under a hard budget
(≤25 LLM calls, ≤60 wall seconds — re-checked here against the injected clock
and the reported call counter); pass → activate_prompt_version stamps gated_at
and the agent goes active; fail/timeout → back to draft with the eval report
attached. Idempotent per (prompt_version, suite): a completed evaluation is
never repeated, and a running one is never doubled.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol

from procuregraph.application.agents.activate_prompt_version import (
    ActivatePromptVersion,
    ActivatePromptVersionCommand,
)
from procuregraph.application.ports.eval_reports import EvalReport
from procuregraph.domain.agents.errors import InvalidPromptVersionError
from procuregraph.domain.agents.status import AgentStatus
from procuregraph.domain.evidence.envelope import EventDraft

if TYPE_CHECKING:
    from procuregraph.application.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
    from procuregraph.domain.agents.prompt_version import PromptVersion
    from procuregraph.domain.shared.clock import Clock
    from procuregraph.domain.shared.ids import AgentId, MissionId, PromptVersionId

MAX_EVALUATION_CALLS = 25
MAX_EVALUATION_WALL_SECONDS = 60.0
GATES_TOTAL = 5  # four hard gates + determinism (design/05 §4)


class JobRunner(Protocol):
    """Schedules a named background coroutine; implementations own its lifetime."""

    def schedule(self, name: str, run: Callable[[], Awaitable[None]]) -> None:
        """Start the job unless one with the same name is already running."""
        ...


@dataclass(frozen=True)
class EvaluationBudget:
    """The design/01 §8 hard bound on one candidate evaluation."""

    max_calls: int = MAX_EVALUATION_CALLS
    max_wall_seconds: float = MAX_EVALUATION_WALL_SECONDS


@dataclass(frozen=True)
class CandidateEvaluation:
    """A completed run: the persistable report plus verdict and cost accounting."""

    report: EvalReport
    passed: bool
    failures: tuple[str, ...]
    call_count: int


@dataclass(frozen=True)
class EvaluationFailure:
    """An expected failure (budget exhausted, provider outage) — data, not a bug."""

    reason: str
    detail: str


class CandidateEvaluator(Protocol):
    """Runs the Tier-2 suite for one candidate prompt under an explicit budget."""

    async def evaluate(
        self, prompt: PromptVersion, role: str, budget: EvaluationBudget
    ) -> CandidateEvaluation | EvaluationFailure:
        """Evaluate the candidate; expected failures return typed data."""
        ...


class EvaluationOutcome(StrEnum):
    SCHEDULED = "scheduled"
    ALREADY_EVALUATED = "already_evaluated"
    ALREADY_RUNNING = "already_running"
    ACTIVATED = "activated"
    RETURNED_TO_DRAFT = "returned_to_draft"


@dataclass(frozen=True)
class EvaluateCandidateCommand:
    agent_id: AgentId
    prompt_version_id: PromptVersionId
    mission_id: MissionId
    role: str = "buyer"
    suite: str = "tier2"


@dataclass(frozen=True)
class EvaluateCandidateResult:
    outcome: EvaluationOutcome


@dataclass(frozen=True)
class EvaluateCandidate:
    """draft→evaluating, bounded background run, then activation or draft+report."""

    uow: UnitOfWorkFactory
    clock: Clock
    jobs: JobRunner
    evaluator: CandidateEvaluator
    activation: ActivatePromptVersion
    budget: EvaluationBudget = field(default_factory=EvaluationBudget)

    async def execute(self, command: EvaluateCandidateCommand) -> EvaluateCandidateResult:
        """Mark the agent evaluating and schedule the bounded background run."""
        async with self.uow() as uow:
            existing = await uow.prompt_versions.eval_report(command.prompt_version_id)
            if existing is not None:
                return EvaluateCandidateResult(EvaluationOutcome.ALREADY_EVALUATED)
            agent = await uow.agents.get_for_update(command.agent_id)
            if agent.status is AgentStatus.EVALUATING:
                return EvaluateCandidateResult(EvaluationOutcome.ALREADY_RUNNING)
            prompt = await uow.prompt_versions.get(command.prompt_version_id)
            if prompt.agent_id != command.agent_id:
                raise InvalidPromptVersionError("prompt version belongs to another agent")
            agent.begin_evaluation()
            await self._append_progress(uow, command, completed_percent=0, gates_passed=0)
            await uow.commit()
        self.jobs.schedule(job_name(command), lambda: self._run_and_discard(command))
        return EvaluateCandidateResult(EvaluationOutcome.SCHEDULED)

    async def run_scheduled(self, command: EvaluateCandidateCommand) -> EvaluateCandidateResult:
        """The background body: evaluate under the hard budget, then finalize."""
        async with self.uow() as uow:
            existing = await uow.prompt_versions.eval_report(command.prompt_version_id)
            if existing is not None:
                return EvaluateCandidateResult(EvaluationOutcome.ALREADY_EVALUATED)
            prompt = await uow.prompt_versions.get(command.prompt_version_id)
        started_at = self.clock.now()
        outcome = await self.evaluator.evaluate(prompt, command.role, self.budget)
        elapsed_seconds = (self.clock.now() - started_at).total_seconds()
        checked = _enforce_budget(outcome, elapsed_seconds, self.budget)
        if isinstance(checked, CandidateEvaluation) and checked.passed:
            return await self._finalize_pass(command, checked)
        return await self._finalize_fail(command, checked)

    async def _run_and_discard(self, command: EvaluateCandidateCommand) -> None:
        await self.run_scheduled(command)

    async def _finalize_pass(
        self, command: EvaluateCandidateCommand, evaluation: CandidateEvaluation
    ) -> EvaluateCandidateResult:
        async with self.uow() as uow:
            await uow.prompt_versions.save_eval_report(command.prompt_version_id, evaluation.report)
            await self._append_progress(
                uow, command, completed_percent=100, gates_passed=GATES_TOTAL
            )
            await uow.commit()
        activation = await self.activation.execute(
            ActivatePromptVersionCommand(command.agent_id, command.prompt_version_id)
        )
        if not activation.activated:
            # Defensive consistency: the evaluator said pass but the gates read
            # differently from the saved report — never leave the agent evaluating.
            return await self._finalize_fail(command, evaluation)
        async with self.uow() as uow:
            await uow.ledger_head.append(
                command.mission_id,
                EventDraft(
                    event_type="agent.activated",
                    occurred_at=self.clock.now(),
                    payload={
                        "agent_id": str(command.agent_id),
                        "prompt_version_id": str(command.prompt_version_id),
                        "state": "active",
                    },
                ),
            )
            await uow.commit()
        return EvaluateCandidateResult(EvaluationOutcome.ACTIVATED)

    async def _finalize_fail(
        self,
        command: EvaluateCandidateCommand,
        outcome: CandidateEvaluation | EvaluationFailure,
    ) -> EvaluateCandidateResult:
        report, gates_passed = _report_for(outcome, command.suite)
        async with self.uow() as uow:
            agent = await uow.agents.get_for_update(command.agent_id)
            agent.end_evaluation()
            existing = await uow.prompt_versions.eval_report(command.prompt_version_id)
            if existing is None:
                await uow.prompt_versions.save_eval_report(command.prompt_version_id, report)
            await self._append_progress(
                uow, command, completed_percent=100, gates_passed=gates_passed
            )
            await uow.commit()
        return EvaluateCandidateResult(EvaluationOutcome.RETURNED_TO_DRAFT)

    async def _append_progress(
        self,
        uow: UnitOfWork,
        command: EvaluateCandidateCommand,
        completed_percent: int,
        gates_passed: int,
    ) -> None:
        await uow.ledger_head.append(
            command.mission_id,
            EventDraft(
                event_type="agent.eval_progress",
                occurred_at=self.clock.now(),
                payload={
                    "agent_id": str(command.agent_id),
                    "prompt_version_id": str(command.prompt_version_id),
                    "state": "evaluating",
                    "completed_percent": completed_percent,
                    "gates_passed": gates_passed,
                    "gates_total": GATES_TOTAL,
                },
            ),
        )


def job_name(command: EvaluateCandidateCommand) -> str:
    """The idempotency name: one running job per (prompt_version, suite)."""
    return f"candidate-eval:{command.prompt_version_id}:{command.suite}"


def _enforce_budget(
    outcome: CandidateEvaluation | EvaluationFailure,
    elapsed_seconds: float,
    budget: EvaluationBudget,
) -> CandidateEvaluation | EvaluationFailure:
    if isinstance(outcome, EvaluationFailure):
        return outcome
    if elapsed_seconds > budget.max_wall_seconds:
        return EvaluationFailure(
            reason="budget_exceeded",
            detail=f"wall clock {elapsed_seconds:.1f}s > {budget.max_wall_seconds:.1f}s",
        )
    if outcome.call_count > budget.max_calls:
        return EvaluationFailure(
            reason="budget_exceeded",
            detail=f"{outcome.call_count} LLM calls > {budget.max_calls}",
        )
    return outcome


def _report_for(
    outcome: CandidateEvaluation | EvaluationFailure, suite: str
) -> tuple[EvalReport, int]:
    if isinstance(outcome, CandidateEvaluation):
        return outcome.report, max(GATES_TOTAL - len(outcome.failures), 0)
    failure_report = EvalReport(
        metrics={},
        determinism_runs=0,
        determinism_passes=0,
        raw={"source": suite, "failure": outcome.reason, "detail": outcome.detail},
    )
    return failure_report, 0
