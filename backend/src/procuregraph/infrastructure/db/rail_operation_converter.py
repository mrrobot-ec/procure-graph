"""Anti-corruption conversion for durable rail operations."""

from __future__ import annotations

from datetime import datetime
from typing import cast
from uuid import UUID

from procuregraph.application.ports.records import (
    RailOperation,
    RailOperationStatus,
    RailOperationType,
)
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.ids import AttemptId, CredentialId, PaymentId
from procuregraph.infrastructure.db.row_types import PersistenceRow


def from_domain(operation: RailOperation) -> dict[str, object]:
    return {
        "id": operation.id,
        "rail": "rain" if operation.rail is Rail.RAIN_CARD else operation.rail.value,
        "operation_type": operation.operation_type.value,
        "proposal_id": operation.proposal_id,
        "attempt_id": operation.attempt_id,
        "credential_id": operation.credential_id,
        "idempotency_key": operation.idempotency_key,
        "request_digest": operation.request_digest,
        "status": operation.status.value,
        "owner": operation.owner,
        "lease_expires_at": operation.lease_expires_at,
        "recovery_payload": operation.recovery_payload,
        "external_ref": operation.external_ref,
        "response_redacted": operation.response_redacted,
        "failure_class": operation.failure_class,
    }


def to_domain(row: PersistenceRow) -> RailOperation:
    rail_value = cast(str, row["rail"])
    attempt = cast(UUID | None, row["attempt_id"])
    credential = cast(UUID | None, row["credential_id"])
    return RailOperation(
        id=cast(UUID, row["id"]),
        rail=Rail.RAIN_CARD if rail_value == "rain" else Rail(rail_value),
        operation_type=RailOperationType(cast(str, row["operation_type"])),
        proposal_id=PaymentId(cast(UUID, row["proposal_id"])),
        idempotency_key=cast(str, row["idempotency_key"]),
        request_digest=cast(str, row["request_digest"]),
        status=RailOperationStatus(cast(str, row["status"])),
        attempt_id=AttemptId(attempt) if attempt is not None else None,
        credential_id=CredentialId(credential) if credential is not None else None,
        owner=cast(UUID | None, row["owner"]),
        lease_expires_at=cast(datetime | None, row["lease_expires_at"]),
        recovery_payload=cast(dict[str, object] | None, row["recovery_payload"]),
        external_ref=cast(str | None, row["external_ref"]),
        failure_class=cast(str | None, row["failure_class"]),
        response_redacted=cast(dict[str, object] | None, row["response_redacted"]),
    )


__all__ = ["from_domain", "to_domain"]
