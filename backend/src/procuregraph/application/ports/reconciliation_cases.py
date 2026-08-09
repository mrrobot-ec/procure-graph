"""Manual payment-reconciliation case record."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from procuregraph.domain.shared.ids import AttemptId


class CaseStatus(StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"


@dataclass
class ReconciliationCase:
    id: UUID
    attempt_id: AttemptId
    reason: str
    status: CaseStatus = CaseStatus.OPEN
