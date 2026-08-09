"""create_mission: claim API idempotency, compile once, and finalize its replay."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from procuregraph.application.ports.mission_idempotency import (
    MissionClaimDisposition,
    MissionCreationIdempotencyPort,
)
from procuregraph.application.ports.mission_queries import MissionQueriesPort, MissionReadModel
from procuregraph.application.procurement.compile_mandate import (
    CompileMandateCommand,
    CompileMandateResult,
)
from procuregraph.domain.shared.id_generator import IdGenerator
from procuregraph.domain.shared.ids import MissionId


class MissionCompilation(Protocol):
    """The existing compile-mandate use case surface consumed by mission creation."""

    async def execute(self, command: CompileMandateCommand) -> CompileMandateResult:
        """Compile and persist the mission mandate."""
        ...


class MissionInitializer(Protocol):
    """Optional post-compile setup owned by the selected runtime composition."""

    async def initialize(self, mission: MissionReadModel) -> None:
        """Prepare one created mission before its idempotency response is finalized."""
        ...


class CreateMissionDisposition(StrEnum):
    """Expected create outcomes mapped by the HTTP boundary."""

    CREATED = "created"
    REPLAYED = "replayed"
    IN_PROGRESS = "in_progress"
    FINGERPRINT_MISMATCH = "fingerprint_mismatch"
    INVALID = "invalid"


@dataclass(frozen=True, slots=True)
class CreateMissionCommand:
    """The natural-language mission request and required API idempotency key."""

    nl_request: str
    idempotency_key: str


@dataclass(frozen=True, slots=True)
class CreateMissionResult:
    """A typed create/replay/refusal result; expected failures are data."""

    disposition: CreateMissionDisposition
    mission: MissionReadModel | None = None
    problems: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class CreateMission:
    """Enforce create idempotency around the existing compile-mandate use case."""

    idempotency: MissionCreationIdempotencyPort
    compiler: MissionCompilation
    queries: MissionQueriesPort
    ids: IdGenerator
    initializer: MissionInitializer | None = None

    async def execute(self, command: CreateMissionCommand) -> CreateMissionResult:
        request_hash = _request_hash(command.nl_request)
        claim = await self.idempotency.claim(command.idempotency_key, request_hash)
        if claim.disposition is MissionClaimDisposition.COMPLETED:
            if claim.response is None:
                raise RuntimeError("completed mission idempotency claim has no response")
            return CreateMissionResult(CreateMissionDisposition.REPLAYED, claim.response)
        if claim.disposition is MissionClaimDisposition.IN_PROGRESS:
            return CreateMissionResult(CreateMissionDisposition.IN_PROGRESS)
        if claim.disposition is MissionClaimDisposition.FINGERPRINT_MISMATCH:
            return CreateMissionResult(CreateMissionDisposition.FINGERPRINT_MISMATCH)
        if claim.owner is None:
            raise RuntimeError("claimed mission idempotency row has no owner")
        return await self._compile(command, request_hash, claim.owner)

    async def _compile(
        self, command: CreateMissionCommand, request_hash: str, owner: UUID
    ) -> CreateMissionResult:
        try:
            compiled = await self.compiler.execute(
                CompileMandateCommand(MissionId(owner), command.nl_request)
            )
            if not compiled.compiled:
                await self.idempotency.fail(command.idempotency_key, request_hash, owner)
                return CreateMissionResult(
                    CreateMissionDisposition.INVALID, problems=compiled.problems
                )
            mission = await self.queries.get(compiled.mission_id)
            if mission is None:
                raise RuntimeError("compiled mission is missing from the read model")
            if self.initializer is not None:
                await self.initializer.initialize(mission)
            await self.idempotency.complete(command.idempotency_key, request_hash, owner, mission)
            return CreateMissionResult(CreateMissionDisposition.CREATED, mission)
        except Exception:
            await self.idempotency.fail(command.idempotency_key, request_hash, owner)
            raise


def _request_hash(nl_request: str) -> str:
    canonical = json.dumps(
        {"nl_request": nl_request}, sort_keys=True, separators=(",", ":")
    ).encode()
    return hashlib.sha256(canonical).hexdigest()
