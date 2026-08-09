from collections.abc import Mapping
from datetime import datetime
from typing import Protocol
from uuid import UUID

from procuregraph.application.ports.rail_operations import RailOperation, RailOperationType
from procuregraph.domain.payment.rail import Rail


class RailOperationsRepository(Protocol):
    async def add(self, operation: RailOperation) -> None: ...

    async def by_key(
        self, rail: Rail, operation_type: RailOperationType, idempotency_key: str
    ) -> RailOperation | None: ...

    async def by_id(self, operation_id: UUID) -> RailOperation | None: ...

    async def try_take_over(
        self, operation_id: UUID, owner: UUID, lease_expires_at: datetime
    ) -> bool: ...

    async def claim_unfinished(
        self, owner: UUID, lease_expires_at: datetime, limit: int
    ) -> tuple[RailOperation, ...]: ...

    async def complete(
        self,
        operation_id: UUID,
        external_ref: str | None,
        response_redacted: Mapping[str, object] | None = None,
    ) -> None: ...

    async def fail(self, operation_id: UUID, failure_class: str) -> None: ...

    async def mark_unknown(self, operation_id: UUID, failure_class: str) -> None: ...
