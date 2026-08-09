from typing import Protocol

from procuregraph.application.ports.eval_reports import EvalReport
from procuregraph.domain.agents.prompt_version import PromptVersion
from procuregraph.domain.shared.ids import AgentId, PromptVersionId


class PromptVersionsRepository(Protocol):
    async def add(self, prompt: PromptVersion) -> None: ...

    async def get(self, prompt_version_id: PromptVersionId) -> PromptVersion: ...

    async def latest_version(self, agent_id: AgentId) -> int: ...

    async def replace(self, prompt: PromptVersion) -> None: ...

    async def eval_report(self, prompt_version_id: PromptVersionId) -> EvalReport | None: ...

    async def save_eval_report(
        self, prompt_version_id: PromptVersionId, report: EvalReport
    ) -> None: ...
