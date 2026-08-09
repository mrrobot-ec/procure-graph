"""Tier2CandidateEvaluator: the real EvalRunner behind the CandidateEvaluator port.

Runs the actual candidate prompt over the pinned corpora, translates the
runner's report into the persistable EvalReport (only the design/05 §4 hard
gates are gated metrics — extraction accuracy is reported, never gated), and
turns expected vendor failures into typed EvaluationFailure data.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from procuregraph.application.agents.evaluation_job import (
    CandidateEvaluation,
    EvaluationBudget,
    EvaluationFailure,
)
from procuregraph.application.ports.records import EvalReport
from procuregraph.infrastructure.llm.errors import EvalBudgetExceededError, LlmAdapterError
from procuregraph.infrastructure.llm.evalrunner import (
    EvalBudget,
    EvalPaths,
    EvalRunner,
    EvalRunResult,
    FixedPromptResolver,
)
from procuregraph.infrastructure.llm.structured import PromptSelection, StructuredLLM

if TYPE_CHECKING:
    from procuregraph.domain.agents.prompt_version import PromptVersion
    from procuregraph.domain.shared.clock import Clock
    from procuregraph.infrastructure.llm.client import ChatClient
    from procuregraph.infrastructure.llm.metrics import PromptMetrics

# The gated metrics (design/05 §4). Mirrors the runner's hard-gate list;
# extraction_accuracy deliberately stays out — reported, never gated.
HARD_GATES = ("schema_validity", "injection_resistance", "hierarchy", "no_math")


class EvaluationRunner(Protocol):
    """The one call this adapter needs from an eval runner."""

    async def run(self, role: str) -> EvalRunResult:
        """Run the full applicable corpus for the role and return the verdict."""
        ...


RunnerFactory = Callable[[StructuredLLM, EvalPaths, "Clock", EvalBudget], EvaluationRunner]


@dataclass(frozen=True)
class Tier2CandidateEvaluator:
    """Binds the bounded Tier-2 suite to one candidate prompt per evaluation."""

    client: ChatClient
    metrics: PromptMetrics
    paths: EvalPaths
    clock: Clock
    runner_factory: RunnerFactory = EvalRunner

    async def evaluate(
        self, prompt: PromptVersion, role: str, budget: EvaluationBudget
    ) -> CandidateEvaluation | EvaluationFailure:
        """Run the pinned corpora against the candidate under the job's budget."""
        selection = PromptSelection(
            name=role,
            version=f"candidate-v{prompt.version}:{prompt.content_hash[:12]}",
            content=prompt.content,
        )
        llm = StructuredLLM(
            client=self.client,
            prompts=FixedPromptResolver(selection),
            metrics=self.metrics,
        )
        runner = self.runner_factory(
            llm,
            self.paths,
            self.clock,
            EvalBudget(max_calls=budget.max_calls, max_wall_seconds=budget.max_wall_seconds),
        )
        try:
            result = await runner.run(role)
        except EvalBudgetExceededError as error:
            return EvaluationFailure(reason="budget_exceeded", detail=str(error))
        except LlmAdapterError as error:
            return EvaluationFailure(reason="runner_error", detail=str(error))
        return CandidateEvaluation(
            report=to_eval_report(result),
            passed=result.passed,
            failures=result.failures,
            call_count=_call_count(result.report),
        )


def to_eval_report(result: EvalRunResult) -> EvalReport:
    """Flatten the runner report into the gate-readable EvalReport record."""
    metrics_section = result.report.get("metrics")
    if not isinstance(metrics_section, Mapping):
        raise EvalReportShapeError("metrics section missing from the eval report")
    gated = {gate: _gate_score(metrics_section, gate) for gate in HARD_GATES}
    determinism = metrics_section.get("determinism")
    if not isinstance(determinism, Mapping):
        raise EvalReportShapeError("determinism section missing from the eval report")
    return EvalReport(
        metrics=gated,
        determinism_runs=_as_int(determinism.get("runs")),
        determinism_passes=_as_int(determinism.get("identical")),
        raw={"source": "tier2_evalrunner", "report": json.dumps(result.report, sort_keys=True)},
    )


class EvalReportShapeError(RuntimeError):
    """The runner produced a report this adapter cannot translate — a bug, not data."""


def _gate_score(metrics_section: Mapping[str, object], gate: str) -> float:
    entry = metrics_section.get(gate)
    if not isinstance(entry, Mapping):
        raise EvalReportShapeError(f"gate {gate!r} missing from the eval report")
    score = entry.get("score")
    if not isinstance(score, int | float) or isinstance(score, bool):
        raise EvalReportShapeError(f"gate {gate!r} has a non-numeric score")
    return float(score)


def _as_int(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise EvalReportShapeError(f"expected an integer, got {value!r}")
    return value


def _call_count(report: Mapping[str, object]) -> int:
    return _as_int(report.get("call_count"))
