"""Anti-corruption conversion for prompt versions and eval reports."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import cast
from uuid import UUID

from procuregraph.application.ports.records import EvalReport
from procuregraph.domain.agents.prompt_version import PromptVersion
from procuregraph.domain.shared.ids import AgentId, PromptVersionId
from procuregraph.infrastructure.db.row_types import PersistenceRow


def from_domain(prompt: PromptVersion) -> dict[str, object]:
    return {
        "id": prompt.id,
        "agent_id": prompt.agent_id,
        "version": prompt.version,
        "content": prompt.content,
        "content_hash": prompt.content_hash,
        "boilerplate_hash": prompt.boilerplate_hash,
        "gated_at": prompt.gated_at,
    }


def to_domain(row: PersistenceRow) -> PromptVersion:
    return PromptVersion(
        id=PromptVersionId(cast(UUID, row["id"])),
        agent_id=AgentId(cast(UUID, row["agent_id"])),
        version=cast(int, row["version"]),
        content=cast(str, row["content"]),
        content_hash=cast(str, row["content_hash"]),
        boilerplate_hash=cast(str, row["boilerplate_hash"]),
        gated_at=cast(datetime | None, row["gated_at"]),
    )


def report_to_domain(value: object) -> EvalReport | None:
    if value is None:
        return None
    payload = cast(Mapping[str, object], value)
    return EvalReport(
        metrics=cast(Mapping[str, float], payload["metrics"]),
        determinism_runs=cast(int, payload["determinism_runs"]),
        determinism_passes=cast(int, payload["determinism_passes"]),
        raw=cast(Mapping[str, str], payload.get("raw", {})),
    )


def report_from_domain(report: EvalReport) -> dict[str, object]:
    return {
        "metrics": dict(report.metrics),
        "determinism_runs": report.determinism_runs,
        "determinism_passes": report.determinism_passes,
        "raw": dict(report.raw),
    }


__all__ = ["from_domain", "report_from_domain", "report_to_domain", "to_domain"]
