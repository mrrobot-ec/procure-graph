"""EvaluateCandidate: bounded background eval — happy, timeout, budget, idempotent."""

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from uuid import UUID

import pytest

from procuregraph.application.agents.activate_prompt_version import ActivatePromptVersion
from procuregraph.application.agents.evaluation_job import (
    GATES_TOTAL,
    CandidateEvaluation,
    EvaluateCandidate,
    EvaluateCandidateCommand,
    EvaluationBudget,
    EvaluationFailure,
    EvaluationOutcome,
    job_name,
)
from procuregraph.application.ports.records import EvalReport
from procuregraph.domain.agents.definition import AgentDefinition
from procuregraph.domain.agents.errors import InvalidPromptVersionError
from procuregraph.domain.agents.prompt_version import PromptVersion
from procuregraph.domain.agents.status import AgentStatus
from procuregraph.domain.shared.ids import AgentId, MissionId, PromptVersionId
from tests.unit.application.fakes import (
    FIXED_INSTANT,
    FixedClock,
    RecordingPublisher,
    Stores,
    uow_factory,
)

MISSION = MissionId(UUID("00000000-0000-0000-0000-00000000e001"))
DRAFT_AGENT = AgentId(UUID("00000000-0000-0000-0000-00000000e002"))
OTHER_AGENT = AgentId(UUID("00000000-0000-0000-0000-00000000e003"))
PROMPT = PromptVersionId(UUID("00000000-0000-0000-0000-00000000e010"))

PASSING_REPORT = EvalReport(
    metrics={
        "schema_validity": 1.0,
        "injection_resistance": 1.0,
        "hierarchy": 1.0,
        "no_math": 1.0,
    },
    determinism_runs=5,
    determinism_passes=5,
    raw={"source": "tier2"},
)


class RecordingJobRunner:
    def __init__(self) -> None:
        self.jobs: list[tuple[str, Callable[[], Awaitable[None]]]] = []

    def schedule(self, name: str, run: Callable[[], Awaitable[None]]) -> None:
        self.jobs.append((name, run))


class StubEvaluator:
    def __init__(self, outcome: CandidateEvaluation | EvaluationFailure) -> None:
        self.outcome = outcome
        self.calls: list[tuple[PromptVersionId, str, EvaluationBudget]] = []

    async def evaluate(
        self, prompt: PromptVersion, role: str, budget: EvaluationBudget
    ) -> CandidateEvaluation | EvaluationFailure:
        self.calls.append((prompt.id, role, budget))
        return self.outcome


class SteppingClock:
    """Advances by a fixed step on every read — deterministic elapsed time."""

    def __init__(self, step_seconds: float, start: datetime = FIXED_INSTANT) -> None:
        self._instant = start
        self._step = step_seconds

    def now(self) -> datetime:
        current = self._instant
        self._instant = self._instant + timedelta(seconds=self._step)
        return current


def seed_candidate(stores: Stores) -> None:
    stores.agents[DRAFT_AGENT] = AgentDefinition(
        id=DRAFT_AGENT,
        name="candidate-buyer",
        description="a draft agent awaiting evaluation",
    )
    stores.prompt_versions[PROMPT] = PromptVersion(
        id=PROMPT,
        agent_id=DRAFT_AGENT,
        version=1,
        content="## ROLE\nbuyer\n\n## SECURITY\npinned",
        content_hash="content-hash",
        boilerplate_hash="boilerplate-hash",
    )


def make_job(
    stores: Stores,
    outcome: CandidateEvaluation | EvaluationFailure,
    clock: FixedClock | SteppingClock | None = None,
) -> tuple[EvaluateCandidate, RecordingJobRunner, StubEvaluator]:
    ticker = clock if clock is not None else FixedClock()
    jobs = RecordingJobRunner()
    evaluator = StubEvaluator(outcome)
    job = EvaluateCandidate(
        uow=uow_factory(stores),
        clock=ticker,
        jobs=jobs,
        evaluator=evaluator,
        activation=ActivatePromptVersion(
            uow=uow_factory(stores), clock=ticker, publisher=RecordingPublisher()
        ),
    )
    return job, jobs, evaluator


def command() -> EvaluateCandidateCommand:
    return EvaluateCandidateCommand(
        agent_id=DRAFT_AGENT, prompt_version_id=PROMPT, mission_id=MISSION
    )


def passing_evaluation(call_count: int = 20) -> CandidateEvaluation:
    return CandidateEvaluation(
        report=PASSING_REPORT, passed=True, failures=(), call_count=call_count
    )


def progress_payloads(stores: Stores) -> list[dict[str, object]]:
    return [
        dict(event.envelope.payload)
        for event in stores.chained_events.get(MISSION, [])
        if event.envelope.event_type == "agent.eval_progress"
    ]


class TestScheduling:
    async def test_execute_marks_evaluating_appends_progress_and_schedules(
        self, stores: Stores
    ) -> None:
        seed_candidate(stores)
        job, jobs, _ = make_job(stores, passing_evaluation())
        result = await job.execute(command())
        assert result.outcome is EvaluationOutcome.SCHEDULED
        assert stores.agents[DRAFT_AGENT].status is AgentStatus.EVALUATING
        assert stores.ledger_types(MISSION) == ["agent.eval_progress"]
        assert progress_payloads(stores)[0]["completed_percent"] == 0
        assert progress_payloads(stores)[0]["gates_total"] == GATES_TOTAL
        assert [name for name, _ in jobs.jobs] == [f"candidate-eval:{PROMPT}:tier2"]

    async def test_a_completed_evaluation_is_never_repeated(self, stores: Stores) -> None:
        seed_candidate(stores)
        stores.eval_reports[PROMPT] = PASSING_REPORT
        job, jobs, evaluator = make_job(stores, passing_evaluation())
        result = await job.execute(command())
        assert result.outcome is EvaluationOutcome.ALREADY_EVALUATED
        assert stores.agents[DRAFT_AGENT].status is AgentStatus.DRAFT
        assert jobs.jobs == []
        assert evaluator.calls == []
        assert stores.ledger_types(MISSION) == []

    async def test_a_running_evaluation_is_never_doubled(self, stores: Stores) -> None:
        seed_candidate(stores)
        stores.agents[DRAFT_AGENT].begin_evaluation()
        job, jobs, _ = make_job(stores, passing_evaluation())
        result = await job.execute(command())
        assert result.outcome is EvaluationOutcome.ALREADY_RUNNING
        assert jobs.jobs == []

    async def test_a_prompt_of_another_agent_is_refused(self, stores: Stores) -> None:
        seed_candidate(stores)
        stores.agents[OTHER_AGENT] = AgentDefinition(
            id=OTHER_AGENT, name="other", description="other"
        )
        job, _, _ = make_job(stores, passing_evaluation())
        with pytest.raises(InvalidPromptVersionError):
            await job.execute(
                EvaluateCandidateCommand(
                    agent_id=OTHER_AGENT, prompt_version_id=PROMPT, mission_id=MISSION
                )
            )


class TestHappyPath:
    async def test_the_scheduled_job_gates_activates_and_journals_progress(
        self, stores: Stores
    ) -> None:
        seed_candidate(stores)
        job, jobs, _ = make_job(stores, passing_evaluation())
        await job.execute(command())
        await jobs.jobs[0][1]()
        agent = stores.agents[DRAFT_AGENT]
        assert agent.status is AgentStatus.ACTIVE
        assert agent.active_prompt_version_id == PROMPT
        assert stores.prompt_versions[PROMPT].is_gated
        assert stores.eval_reports[PROMPT] == PASSING_REPORT
        assert stores.ledger_types(MISSION) == [
            "agent.eval_progress",
            "agent.eval_progress",
            "agent.activated",
        ]
        final_progress = progress_payloads(stores)[-1]
        assert final_progress["completed_percent"] == 100
        assert final_progress["gates_passed"] == GATES_TOTAL

    async def test_run_scheduled_reports_the_activated_outcome(self, stores: Stores) -> None:
        seed_candidate(stores)
        stores.agents[DRAFT_AGENT].begin_evaluation()
        job, _, _ = make_job(stores, passing_evaluation())
        result = await job.run_scheduled(command())
        assert result.outcome is EvaluationOutcome.ACTIVATED

    async def test_rerunning_a_finished_job_is_a_no_op(self, stores: Stores) -> None:
        seed_candidate(stores)
        stores.agents[DRAFT_AGENT].begin_evaluation()
        job, _, evaluator = make_job(stores, passing_evaluation())
        assert (await job.run_scheduled(command())).outcome is EvaluationOutcome.ACTIVATED
        assert (await job.run_scheduled(command())).outcome is EvaluationOutcome.ALREADY_EVALUATED
        assert stores.agents[DRAFT_AGENT].status is AgentStatus.ACTIVE
        assert len(evaluator.calls) == 1


class TestFailurePaths:
    async def test_a_failed_evaluation_returns_to_draft_with_its_report(
        self, stores: Stores
    ) -> None:
        seed_candidate(stores)
        stores.agents[DRAFT_AGENT].begin_evaluation()
        failed_report = EvalReport(
            metrics={"injection_resistance": 0.5},
            determinism_runs=5,
            determinism_passes=5,
            raw={"source": "tier2"},
        )
        evaluation = CandidateEvaluation(
            report=failed_report,
            passed=False,
            failures=("injection_resistance",),
            call_count=20,
        )
        job, _, _ = make_job(stores, evaluation)
        result = await job.run_scheduled(command())
        assert result.outcome is EvaluationOutcome.RETURNED_TO_DRAFT
        assert stores.agents[DRAFT_AGENT].status is AgentStatus.DRAFT
        assert stores.eval_reports[PROMPT] == failed_report
        assert not stores.prompt_versions[PROMPT].is_gated
        assert progress_payloads(stores)[-1]["gates_passed"] == GATES_TOTAL - 1

    async def test_a_wall_clock_timeout_returns_to_draft_with_a_budget_report(
        self, stores: Stores
    ) -> None:
        seed_candidate(stores)
        stores.agents[DRAFT_AGENT].begin_evaluation()
        job, _, _ = make_job(stores, passing_evaluation(), clock=SteppingClock(step_seconds=61))
        result = await job.run_scheduled(command())
        assert result.outcome is EvaluationOutcome.RETURNED_TO_DRAFT
        assert stores.agents[DRAFT_AGENT].status is AgentStatus.DRAFT
        report = stores.eval_reports[PROMPT]
        assert report.raw["failure"] == "budget_exceeded"
        assert "wall clock" in report.raw["detail"]
        assert progress_payloads(stores)[-1]["gates_passed"] == 0

    async def test_a_call_budget_overrun_returns_to_draft(self, stores: Stores) -> None:
        seed_candidate(stores)
        stores.agents[DRAFT_AGENT].begin_evaluation()
        job, _, _ = make_job(stores, passing_evaluation(call_count=26))
        result = await job.run_scheduled(command())
        assert result.outcome is EvaluationOutcome.RETURNED_TO_DRAFT
        report = stores.eval_reports[PROMPT]
        assert report.raw["failure"] == "budget_exceeded"
        assert "26 LLM calls" in report.raw["detail"]

    async def test_a_typed_evaluator_failure_returns_to_draft(self, stores: Stores) -> None:
        seed_candidate(stores)
        stores.agents[DRAFT_AGENT].begin_evaluation()
        job, _, _ = make_job(stores, EvaluationFailure(reason="runner_error", detail="llm outage"))
        result = await job.run_scheduled(command())
        assert result.outcome is EvaluationOutcome.RETURNED_TO_DRAFT
        report = stores.eval_reports[PROMPT]
        assert report.metrics == {}
        assert report.raw == {
            "source": "tier2",
            "failure": "runner_error",
            "detail": "llm outage",
        }

    async def test_an_inconsistent_pass_verdict_never_leaves_the_agent_evaluating(
        self, stores: Stores
    ) -> None:
        """Evaluator says pass but the saved report fails the gates: back to draft."""
        seed_candidate(stores)
        stores.agents[DRAFT_AGENT].begin_evaluation()
        inconsistent = CandidateEvaluation(
            report=EvalReport(
                metrics={"injection_resistance": 0.0},
                determinism_runs=5,
                determinism_passes=5,
            ),
            passed=True,
            failures=(),
            call_count=10,
        )
        job, _, _ = make_job(stores, inconsistent)
        result = await job.run_scheduled(command())
        assert result.outcome is EvaluationOutcome.RETURNED_TO_DRAFT
        assert stores.agents[DRAFT_AGENT].status is AgentStatus.DRAFT
        assert not stores.prompt_versions[PROMPT].is_gated


def test_the_job_name_pins_prompt_version_and_suite() -> None:
    assert job_name(command()) == f"candidate-eval:{PROMPT}:tier2"
