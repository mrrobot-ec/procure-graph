"""Anti-corruption conversion for payment attempts."""

from __future__ import annotations

from typing import cast
from uuid import UUID

from procuregraph.domain.payment.attempt import AttemptStatus, PaymentAttempt
from procuregraph.domain.shared.ids import AttemptId, MissionId, PaymentId
from procuregraph.infrastructure.db.row_types import PersistenceRow


def from_domain(attempt: PaymentAttempt) -> dict[str, object]:
    return {
        "id": attempt.id,
        "proposal_id": attempt.proposal_id,
        "mission_id": attempt.mission_id,
        "idempotency_key": attempt.idempotency_key,
        "status": attempt.status.value,
        "rail_ref": attempt.rail_ref,
        # The application port has no request body; the durable key fingerprints its claim.
        "request_digest": attempt.idempotency_key,
    }


def to_domain(row: PersistenceRow) -> PaymentAttempt:
    return PaymentAttempt(
        id=AttemptId(cast(UUID, row["id"])),
        proposal_id=PaymentId(cast(UUID, row["proposal_id"])),
        mission_id=MissionId(cast(UUID, row["mission_id"])),
        idempotency_key=cast(str, row["idempotency_key"]),
        status=AttemptStatus(cast(str, row["status"])),
        rail_ref=cast(str | None, row["rail_ref"]),
    )


__all__ = ["from_domain", "to_domain"]
