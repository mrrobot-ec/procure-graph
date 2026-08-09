"""Prompt-version list and evaluation-report HTTP queries."""

from datetime import UTC, datetime
from uuid import UUID

from procuregraph.application.ports.prompt_queries import (
    EvalReportReadModel,
    PromptVersionReadModel,
)
from procuregraph.domain.shared.ids import AgentId, PromptVersionId
from procuregraph.interfaces.api.routers.prompt_versions import router

from .conftest import client_for

AGENT = UUID("11111111-1111-4111-8111-111111111111")
PROMPT = UUID("22222222-2222-4222-8222-222222222222")


class FakePrompts:
    def __init__(self) -> None:
        self.report: EvalReportReadModel | None = EvalReportReadModel(
            PromptVersionId(PROMPT), {"safety": 1.0}, 5, 5, {"fixture": "passed"}
        )

    async def list_versions(self, _agent_id):
        return (
            PromptVersionReadModel(
                PromptVersionId(PROMPT),
                AgentId(AGENT),
                1,
                "content-hash",
                "boilerplate-hash",
                datetime(2026, 8, 8, tzinfo=UTC),
            ),
        )

    async def eval_report(self, _prompt_id):
        return self.report


async def test_prompt_versions_and_eval_report() -> None:
    prompts = FakePrompts()
    client = client_for(router, prompt_queries=prompts)
    async with client:
        versions = await client.get(f"/agents/{AGENT}/prompt-versions")
        report = await client.get(f"/prompt-versions/{PROMPT}/eval-report")
    assert versions.json()["prompt_versions"][0]["version"] == 1
    assert report.json()["determinism_passes"] == 5


async def test_missing_eval_report_and_service() -> None:
    prompts = FakePrompts()
    prompts.report = None
    client = client_for(router, prompt_queries=prompts)
    unavailable_client = client_for(router)
    async with client:
        missing = await client.get(f"/prompt-versions/{PROMPT}/eval-report")
    async with unavailable_client:
        unavailable = await unavailable_client.get(f"/agents/{AGENT}/prompt-versions")
    assert missing.status_code == 404
    assert unavailable.status_code == 503
