"""Whole-transaction retry policy for PostgreSQL serialization conflicts."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from sqlalchemy.exc import DBAPIError

from procuregraph.application.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory

RETRYABLE_SQLSTATES = frozenset({"40001", "40P01"})


def sqlstate(error: DBAPIError) -> str | None:
    """Extract the driver-neutral SQLSTATE from a SQLAlchemy DBAPI error."""
    original = error.orig
    state = getattr(original, "sqlstate", None)
    if state is None:
        state = getattr(original, "pgcode", None)
    return state if isinstance(state, str) else None


def is_retryable(error: DBAPIError) -> bool:
    return sqlstate(error) in RETRYABLE_SQLSTATES


async def run_with_transaction_retry[T](
    factory: UnitOfWorkFactory,
    operation: Callable[[UnitOfWork], Awaitable[T]],
    max_attempts: int = 3,
) -> T:
    """Retry the entire callback, never a statement inside a broken transaction."""
    if max_attempts < 1:
        raise ValueError("max_attempts must be positive")
    attempt_number = 0
    while True:
        attempt_number += 1
        try:
            async with factory() as uow:
                result = await operation(uow)
                await uow.commit()
                return result
        except DBAPIError as error:
            if not is_retryable(error) or attempt_number == max_attempts:
                raise


__all__ = ["RETRYABLE_SQLSTATES", "is_retryable", "run_with_transaction_retry", "sqlstate"]
