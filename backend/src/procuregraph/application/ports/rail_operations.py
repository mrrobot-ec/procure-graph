"""Durable external rail-operation record."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.ids import AttemptId, CredentialId, PaymentId


class RailOperationType(StrEnum):
    ISSUE_CARD = "issue_card"
    FREEZE_CARD = "freeze_card"
    RETIRE_CARD = "retire_card"
    SUBMIT_PAYMENT = "submit_payment"
    CONFIRM_SETTLEMENT = "confirm_settlement"
    REVERSE_PAYMENT = "reverse_payment"
    REFUND_PAYMENT = "refund_payment"
    PROBE_AUTHORIZATION = "probe_authorization"


class RailOperationStatus(StrEnum):
    PREPARED = "prepared"
    IN_PROGRESS = "in_progress"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    UNKNOWN = "unknown"


@dataclass
class RailOperation:
    id: UUID
    rail: Rail
    operation_type: RailOperationType
    proposal_id: PaymentId
    idempotency_key: str
    request_digest: str
    status: RailOperationStatus = RailOperationStatus.IN_PROGRESS
    attempt_id: AttemptId | None = None
    credential_id: CredentialId | None = None
    owner: UUID | None = None
    lease_expires_at: datetime | None = None
    recovery_payload: dict[str, object] | None = None
    external_ref: str | None = None
    failure_class: str | None = None
    response_redacted: dict[str, object] | None = None
