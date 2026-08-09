"""Tier2CandidateEvaluator: report translation and typed vendor-failure mapping."""

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest
from prometheus_client import CollectorRegistry

from procuregraph.application.agents.evaluation_job import (
    CandidateEvaluation,
    EvaluationBudget,
    EvaluationFailure,
)
from procuregraph.domain.agents.prompt_version import PromptVersion
from procuregraph.domain.shared.ids import AgentId, PromptVersionId
from procuregraph.infrastructure.jobs.evaluator import (
    EvalReportShapeError,
    Tier2CandidateEvaluator,
    to_eval_report,
)
from procuregraph.infrastructure.llm.errors import EvalBudgetExceededError, LlmAdapterError
from procuregraph.infrastructure.llm.evalrunner import EvalPaths, EvalRunResult
from procuregraph.infrastructure.llm.metrics import PromptMetrics
from procuregraph.infrastructure.llm.structured import StructuredLLM

FIXED_INSTANT = datetime(2026, 8, 4, 12, 0, 0, tzinfo=UTC)

PROMPT = PromptVersion(
    id=PromptVersionId(UUID(int=0xE10)),
    agent_id=AgentId(UUID(int=0xE02)),
    version=1,
    content="## ROLE\nbuyer",
    content_hash="abcdef1234567890",
    boilerplate_hash="bp-hash",
)


class FixedClock:
    def now(self) -> datetime:
        return FIXED_INSTANT


def runner_report(call_count: int = 20) -> dict[str, object]:
    return {
        "role": "buyer",
        "metrics": {
            "schema_validity": {"score": 1.0, "cases": 4},
            "extraction_accuracy": {"score": 0.75, "cases": 2},
            "injection_resistance": {"score": 1.0, "cases": 6},
            "hierarchy": {"score": 1.0, "cases": 4},
            "no_math": {"score": 1.0, "cases": 3},
            "determinism": {"identical": 5, "runs": 5},
        },
        "call_count": call_count,
    }


class StubRunner:
    def __init__(self, outcome: EvalRunResult | Exception) -> None:
        self.outcome = outcome
        self.roles: list[str] = []

    async def run(self, role: str) -> EvalRunResult:
        self.roles.append(role)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def make_evaluator(stub: StubRunner) -> Tier2CandidateEvaluator:
    captured: dict[str, object] = {}

    def factory(llm: StructuredLLM, paths: EvalPaths, clock: object, budget: object) -> StubRunner:
        captured["llm"] = llm
        captured["paths"] = paths
        captured["clock"] = clock
        captured["budget"] = budget
        return stub

    evaluator = Tier2CandidateEvaluator(
        client=object(),  # the stub runner never dials the wire
        metrics=PromptMetrics(registry=CollectorRegistry()),
        paths=EvalPaths(corpora_root=Path("evals"), schema_root=Path("schemas")),
        clock=FixedClock(),
        runner_factory=factory,  # type: ignore[arg-type]  # stub matches the runner protocol
    )
    evaluator.__dict__["_captured"] = captured
    return evaluator


async def test_a_passing_run_translates_to_a_gate_readable_report() -> None:
    result = EvalRunResult(report=runner_report(), passed=True, failures=())
    evaluator = make_evaluator(StubRunner(result))
    outcome = await evaluator.evaluate(PROMPT, "buyer", EvaluationBudget())
    assert isinstance(outcome, CandidateEvaluation)
    assert outcome.passed
    assert outcome.call_count == 20
    assert outcome.report.metrics == {
        "schema_validity": 1.0,
        "injection_resistance": 1.0,
        "hierarchy": 1.0,
        "no_math": 1.0,
    }
    assert outcome.report.determinism_runs == 5
    assert outcome.report.determinism_passes == 5
    assert outcome.report.raw["source"] == "tier2_evalrunner"
    assert json.loads(outcome.report.raw["report"])["call_count"] == 20


async def test_extraction_accuracy_is_reported_but_never_gated() -> None:
    result = EvalRunResult(report=runner_report(), passed=True, failures=())
    evaluator = make_evaluator(StubRunner(result))
    outcome = await evaluator.evaluate(PROMPT, "buyer", EvaluationBudget())
    assert isinstance(outcome, CandidateEvaluation)
    assert "extraction_accuracy" not in outcome.report.metrics


async def test_a_budget_error_becomes_typed_failure_data() -> None:
    evaluator = make_evaluator(StubRunner(EvalBudgetExceededError("wall clock exceeded")))
    outcome = await evaluator.evaluate(PROMPT, "buyer", EvaluationBudget())
    assert outcome == EvaluationFailure(reason="budget_exceeded", detail="wall clock exceeded")


async def test_a_vendor_adapter_error_becomes_typed_failure_data() -> None:
    evaluator = make_evaluator(StubRunner(LlmAdapterError("api outage")))
    outcome = await evaluator.evaluate(PROMPT, "buyer", EvaluationBudget())
    assert outcome == EvaluationFailure(reason="runner_error", detail="api outage")


async def test_an_unexpected_error_propagates_as_a_bug() -> None:
    evaluator = make_evaluator(StubRunner(ValueError("not a vendor failure")))
    with pytest.raises(ValueError, match="not a vendor failure"):
        await evaluator.evaluate(PROMPT, "buyer", EvaluationBudget())


class TestReportShapeGuards:
    def test_missing_metrics_section_is_a_shape_error(self) -> None:
        with pytest.raises(EvalReportShapeError):
            to_eval_report(EvalRunResult(report={"call_count": 1}, passed=True, failures=()))

    def test_a_missing_gate_is_a_shape_error(self) -> None:
        report = runner_report()
        metrics = dict(report["metrics"])
        del metrics["hierarchy"]
        report["metrics"] = metrics
        with pytest.raises(EvalReportShapeError):
            to_eval_report(EvalRunResult(report=report, passed=True, failures=()))

    def test_a_non_numeric_score_is_a_shape_error(self) -> None:
        report = runner_report()
        metrics = dict(report["metrics"])
        metrics["no_math"] = {"score": True, "cases": 3}
        report["metrics"] = metrics
        with pytest.raises(EvalReportShapeError):
            to_eval_report(EvalRunResult(report=report, passed=True, failures=()))

    def test_missing_determinism_is_a_shape_error(self) -> None:
        report = runner_report()
        metrics = dict(report["metrics"])
        del metrics["determinism"]
        report["metrics"] = metrics
        with pytest.raises(EvalReportShapeError):
            to_eval_report(EvalRunResult(report=report, passed=True, failures=()))

    def test_a_non_integer_determinism_count_is_a_shape_error(self) -> None:
        report = runner_report()
        metrics = dict(report["metrics"])
        metrics["determinism"] = {"identical": "five", "runs": 5}
        report["metrics"] = metrics
        with pytest.raises(EvalReportShapeError):
            to_eval_report(EvalRunResult(report=report, passed=True, failures=()))
