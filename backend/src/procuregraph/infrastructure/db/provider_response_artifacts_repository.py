"""SQL adapter for exact, bounded provider-response artifacts."""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from procuregraph.application.ports.provider_response_artifacts import (
    ProviderResponseArtifact,
)
from procuregraph.domain.evidence.hashing import JsonValue
from procuregraph.domain.shared.ids import AttemptId
from procuregraph.infrastructure.db.row_types import PersistenceRow
from procuregraph.infrastructure.db.tables import provider_response_artifacts


class SqlProviderResponseArtifactsRepository:
    """Store one append-only bounded parser input per payment attempt."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, artifact: ProviderResponseArtifact) -> None:
        await self._session.execute(
            provider_response_artifacts.insert().values(
                id=artifact.id,
                attempt_id=artifact.attempt_id,
                external_ref=artifact.external_ref,
                payload=dict(artifact.payload),
            )
        )

    async def get(self, artifact_id: UUID) -> ProviderResponseArtifact | None:
        row = (
            (
                await self._session.execute(
                    select(provider_response_artifacts).where(
                        provider_response_artifacts.c.id == artifact_id
                    )
                )
            )
            .mappings()
            .one_or_none()
        )
        return _to_artifact(row) if row is not None else None

    async def for_attempt(self, attempt_id: AttemptId) -> ProviderResponseArtifact | None:
        row = (
            (
                await self._session.execute(
                    select(provider_response_artifacts).where(
                        provider_response_artifacts.c.attempt_id == attempt_id
                    )
                )
            )
            .mappings()
            .one_or_none()
        )
        return _to_artifact(row) if row is not None else None


def _to_artifact(row: PersistenceRow) -> ProviderResponseArtifact:
    return ProviderResponseArtifact(
        id=cast(UUID, row["id"]),
        attempt_id=AttemptId(cast(UUID, row["attempt_id"])),
        external_ref=cast(str, row["external_ref"]),
        payload=cast("Mapping[str, JsonValue]", row["payload"]),
    )


__all__ = ["SqlProviderResponseArtifactsRepository"]
