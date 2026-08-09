from typing import Protocol

from procuregraph.domain.payment.attempt import PaymentAttempt
from procuregraph.domain.shared.ids import AttemptId


class AttemptsRepository(Protocol):
    async def add(self, attempt: PaymentAttempt) -> None: ...

    async def get(self, attempt_id: AttemptId) -> PaymentAttempt: ...

    async def get_for_update(self, attempt_id: AttemptId) -> PaymentAttempt: ...

    async def by_idempotency_key(self, key: str) -> PaymentAttempt | None: ...
