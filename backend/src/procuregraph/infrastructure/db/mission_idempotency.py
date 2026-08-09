"""SqlMissionIdempotency: the atomic create-mission claim over `idempotency_keys`.

design/02's semantics table in one statement: `INSERT … ON CONFLICT DO UPDATE`
that only wins the row back when it is safe to re-run (`failed` or an expired
owned lease), and otherwise
RETURNS the incumbent's `status` and `request_hash` so the caller can tell
`completed` from `in_progress` from a fingerprint mismatch WITHOUT a second
read — a read-then-write here would be exactly the TOCTOU the design forbids.

`complete()` stores `(http_status, response)` so a replay returns the stored
pair verbatim (wave-3 finding 7); re-deriving the body through the serializer
would let a schema change silently alter a replayed response.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Final, cast
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from procuregraph.application.ports.mission_idempotency import (
    MissionClaimDisposition,
    MissionCreationClaim,
)
from procuregraph.application.ports.mission_queries import MissionReadModel
from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.domain.shared.ids import MissionId

SCOPE: Final = "create_mission"
CREATED_STATUS: Final = 201
DEFAULT_LEASE_SECONDS: Final = 900

_IN_PROGRESS: Final = "in_progress"
_COMPLETED: Final = "completed"
_FAILED: Final = "failed"

# One round trip. The DO UPDATE fires only for a retryable row with a matching
# fingerprint, so the RETURNING row is either ours (with our owner and renewed
# lease) or the incumbent's untouched state.
_CLAIM: Final = text("""
    INSERT INTO idempotency_keys (
        scope, key, request_hash, status, owner, lease_expires_at
    )
    VALUES (
        :scope, :key, :request_hash, 'in_progress', :owner,
        now() + make_interval(secs => :lease_seconds)
    )
    ON CONFLICT (scope, key) DO UPDATE
        SET status = 'in_progress', owner = EXCLUDED.owner,
            lease_expires_at = EXCLUDED.lease_expires_at,
            http_status = NULL, response = NULL, updated_at = now()
        WHERE idempotency_keys.request_hash = EXCLUDED.request_hash
          AND (idempotency_keys.status = 'failed'
               OR (idempotency_keys.status = 'in_progress'
                   AND idempotency_keys.lease_expires_at <= now()))
    RETURNING status, request_hash, http_status, response, owner, lease_expires_at,
              (xmax = 0) AS inserted
""")

# A concurrent loser gets no RETURNING row at all; it must read the winner.
_READ: Final = text("""
    SELECT status, request_hash, http_status, response, owner, lease_expires_at
      FROM idempotency_keys
     WHERE scope = :scope AND key = :key
""")

_COMPLETE: Final = text("""
    UPDATE idempotency_keys
       SET status = 'completed', http_status = :http_status,
           response = CAST(:response AS jsonb), lease_expires_at = NULL,
           updated_at = now()
     WHERE scope = :scope AND key = :key AND request_hash = :request_hash
       AND owner = :owner AND status = 'in_progress'
""")

_FAIL: Final = text("""
    UPDATE idempotency_keys
       SET status = 'failed', lease_expires_at = NULL, updated_at = now()
     WHERE scope = :scope AND key = :key AND request_hash = :request_hash
       AND owner = :owner AND status = 'in_progress'
""")


class SqlMissionIdempotency:
    """Claims and finalizes the create-mission scope in single SQL statements."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        *,
        owner_factory: Callable[[], UUID] = uuid4,
        lease_seconds: int = DEFAULT_LEASE_SECONDS,
    ) -> None:
        self._sessions = sessions
        self._owner_factory = owner_factory
        self._lease_seconds = lease_seconds

    async def claim(self, key: str, request_hash: str) -> MissionCreationClaim:
        """Claim new/failed work, or report the winning row's disposition."""
        requested_owner = self._owner_factory()
        parameters = {
            "scope": SCOPE,
            "key": key,
            "request_hash": request_hash,
            "owner": requested_owner,
            "lease_seconds": self._lease_seconds,
        }
        async with self._sessions() as session, session.begin():
            row = (await session.execute(_CLAIM, parameters)).mappings().one_or_none()
            if row is None:
                # DO UPDATE's WHERE excluded us: the incumbent row still stands.
                row = (await session.execute(_READ, parameters)).mappings().one_or_none()
            if row is None:  # pragma: no cover - the conflicting row cannot vanish
                raise RuntimeError(f"idempotency row for {key!r} disappeared mid-claim")
            return _disposition(dict(row), request_hash, requested_owner)

    async def complete(
        self, key: str, request_hash: str, owner: UUID, response: MissionReadModel
    ) -> None:
        """Finalize the in-progress claim with the exact body a replay returns."""
        async with self._sessions() as session, session.begin():
            await session.execute(
                _COMPLETE,
                {
                    "scope": SCOPE,
                    "key": key,
                    "request_hash": request_hash,
                    "owner": owner,
                    "http_status": CREATED_STATUS,
                    "response": _encode(response),
                },
            )

    async def fail(self, key: str, request_hash: str, owner: UUID) -> None:
        """Mark the claim retryable so an honest retry may run the work again."""
        async with self._sessions() as session, session.begin():
            await session.execute(
                _FAIL,
                {"scope": SCOPE, "key": key, "request_hash": request_hash, "owner": owner},
            )


def _disposition(
    row: dict[str, object], request_hash: str, requested_owner: UUID
) -> MissionCreationClaim:
    if str(row["request_hash"]) != request_hash:
        return MissionCreationClaim(MissionClaimDisposition.FINGERPRINT_MISMATCH)
    status = str(row["status"])
    if status == _COMPLETED:
        return MissionCreationClaim(MissionClaimDisposition.COMPLETED, _decode(row["response"]))
    if status == _FAILED:  # pragma: no cover - DO UPDATE rewrites failed to in_progress
        return MissionCreationClaim(MissionClaimDisposition.RETRY)
    owner = UUID(str(row["owner"]))
    if owner == requested_owner:
        return MissionCreationClaim(MissionClaimDisposition.CLAIMED, owner=owner)
    return MissionCreationClaim(MissionClaimDisposition.IN_PROGRESS)


def _encode(response: MissionReadModel) -> str:
    return json.dumps(
        {
            "id": str(response.id),
            "objective": response.objective,
            "status": str(response.status),
            "total_budget_minor": response.total_budget_minor,
            "minimum_quality_bp": response.minimum_quality_bp,
            "attack_simulation_enabled": response.attack_simulation_enabled,
        },
        sort_keys=True,
        separators=(",", ":"),
    )


def _decode(raw: object) -> MissionReadModel | None:
    if not isinstance(raw, dict):
        return None
    stored = cast("dict[str, object]", raw)
    return MissionReadModel(
        id=MissionId(UUID(str(stored["id"]))),
        objective=str(stored["objective"]),
        status=MandateStatus(str(stored["status"])),
        total_budget_minor=int(cast(int, stored["total_budget_minor"])),
        minimum_quality_bp=int(cast(int, stored["minimum_quality_bp"])),
        attack_simulation_enabled=bool(stored.get("attack_simulation_enabled", False)),
    )
