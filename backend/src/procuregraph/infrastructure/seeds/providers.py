"""Idempotent provider seeding: stable text ids, INSERT ... ON CONFLICT DO NOTHING."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from sqlalchemy import text

from procuregraph.infrastructure.seeds.catalog import PROVIDERS, SECURITY_SIMULATION_PROVIDERS

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sqlalchemy.ext.asyncio import AsyncEngine

_INSERT_PROVIDER: Final = text(
    "INSERT INTO providers (id, name, rail, category, endpoint_url, trial_endpoint_url)"
    " VALUES (:id, :name, :rail, :category, :endpoint_url, :trial_endpoint_url)"
    " ON CONFLICT (id) DO NOTHING"
)


@dataclass(frozen=True)
class ProviderSeedReport:
    """What one seeding pass did: rows inserted now vs already present."""

    inserted: tuple[str, ...]
    existing: tuple[str, ...]


def provider_rows(environ: Mapping[str, str]) -> tuple[dict[str, str | None], ...]:
    """The §4 provider rows plus the labeled security-simulation FK row."""
    return tuple(
        {
            "id": provider.provider_id,
            "name": provider.name,
            "rail": provider.rail,
            "category": provider.category,
            "endpoint_url": provider.endpoint(environ),
            "trial_endpoint_url": provider.trial_endpoint(environ),
        }
        for provider in (*PROVIDERS, *SECURITY_SIMULATION_PROVIDERS)
    )


async def seed_providers(engine: AsyncEngine, environ: Mapping[str, str]) -> ProviderSeedReport:
    """Insert missing provider rows; stable ids make a second run a no-op."""
    inserted: list[str] = []
    existing: list[str] = []
    async with engine.begin() as connection:
        for row in provider_rows(environ):
            result = await connection.execute(_INSERT_PROVIDER, row)
            target = inserted if result.rowcount == 1 else existing
            target.append(str(row["id"]))
    return ProviderSeedReport(inserted=tuple(inserted), existing=tuple(existing))
