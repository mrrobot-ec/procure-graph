"""Intent-oriented SQL repository for immutable prompt versions."""

from __future__ import annotations

from typing import cast

from sqlalchemy import func, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from procuregraph.application.ports.records import EvalReport
from procuregraph.domain.agents.prompt_version import PromptVersion
from procuregraph.domain.shared.ids import AgentId, PromptVersionId
from procuregraph.infrastructure.db import prompt_version_converter
from procuregraph.infrastructure.db.tables import prompt_versions


class SqlPromptVersionsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, prompt: PromptVersion) -> None:
        await self._session.execute(
            prompt_versions.insert().values(**prompt_version_converter.from_domain(prompt))
        )

    async def get(self, prompt_version_id: PromptVersionId) -> PromptVersion:
        row = (
            (
                await self._session.execute(
                    select(prompt_versions).where(prompt_versions.c.id == prompt_version_id)
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise KeyError(prompt_version_id)
        return prompt_version_converter.to_domain(row)

    async def latest_version(self, agent_id: AgentId) -> int:
        value = (
            await self._session.execute(
                select(func.coalesce(func.max(prompt_versions.c.version), 0)).where(
                    prompt_versions.c.agent_id == agent_id
                )
            )
        ).scalar_one()
        return int(value)

    async def replace(self, prompt: PromptVersion) -> None:
        await self._session.execute(
            update(prompt_versions)
            .where(prompt_versions.c.id == prompt.id)
            .values(gated_at=prompt.gated_at)
        )

    async def eval_report(self, prompt_version_id: PromptVersionId) -> EvalReport | None:
        value = (
            await self._session.execute(
                select(prompt_versions.c.eval_report).where(
                    prompt_versions.c.id == prompt_version_id
                )
            )
        ).scalar_one_or_none()
        return prompt_version_converter.report_to_domain(value)

    async def save_eval_report(
        self, prompt_version_id: PromptVersionId, report: EvalReport
    ) -> None:
        result = cast(
            "CursorResult[tuple[()]]",
            await self._session.execute(
                update(prompt_versions)
                .where(
                    prompt_versions.c.id == prompt_version_id,
                    prompt_versions.c.eval_report.is_(None),
                )
                .values(eval_report=prompt_version_converter.report_from_domain(report))
            ),
        )
        if result.rowcount != 1:
            raise RuntimeError(f"prompt version {prompt_version_id} already has an eval report")


__all__ = ["SqlPromptVersionsRepository"]
