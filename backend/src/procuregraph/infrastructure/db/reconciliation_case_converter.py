"""Anti-corruption conversion for reconciliation cases."""

from __future__ import annotations

from typing import cast
from uuid import UUID

from procuregraph.application.ports.records import CaseStatus, ReconciliationCase
from procuregraph.domain.shared.ids import AttemptId
from procuregraph.infrastructure.db.row_types import PersistenceRow


def from_domain(case: ReconciliationCase) -> dict[str, object]:
    return {
        "id": case.id,
        "attempt_id": case.attempt_id,
        "reason": case.reason,
        "status": case.status.value,
    }


def to_domain(row: PersistenceRow) -> ReconciliationCase:
    return ReconciliationCase(
        id=cast(UUID, row["id"]),
        attempt_id=AttemptId(cast(UUID, row["attempt_id"])),
        reason=cast(str, row["reason"]),
        status=CaseStatus(cast(str, row["status"])),
    )


__all__ = ["from_domain", "to_domain"]
