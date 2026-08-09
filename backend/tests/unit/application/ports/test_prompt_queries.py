"""Prompt query read-model vocabulary."""

from uuid import UUID

from procuregraph.application.ports.prompt_queries import EvalReportReadModel
from procuregraph.domain.shared.ids import PromptVersionId


def test_eval_report_keeps_determinism_counts_and_metrics() -> None:
    report = EvalReportReadModel(PromptVersionId(UUID(int=1)), {"safety": 1.0}, 5, 5, {})
    assert report.determinism_passes == 5
