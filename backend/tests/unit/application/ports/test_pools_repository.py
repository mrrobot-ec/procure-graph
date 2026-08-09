from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest
from sqlalchemy.exc import IntegrityError

from procuregraph.domain.shared.ids import PaymentId
from procuregraph.infrastructure.db.pools_repository import SqlPoolsRepository
from tests.unit.infrastructure.db.conftest import pool


class Diagnostic:
    constraint_name = "different_constraint"


class ForeignKeyDriverError(Exception):
    sqlstate = "23503"
    diag = Diagnostic()


async def test_non_idempotency_integrity_error_is_not_swallowed() -> None:
    session = MagicMock()
    nested = MagicMock()
    nested.__aenter__ = AsyncMock()
    nested.__aexit__ = AsyncMock(return_value=False)
    session.begin_nested.return_value = nested
    session.execute = AsyncMock(
        side_effect=IntegrityError("statement", {}, ForeignKeyDriverError("foreign key"))
    )
    source = pool()
    entry = source.reserve(
        source.available_balance,
        "reserve:new",
        PaymentId(UUID(int=200)),
    )
    with pytest.raises(IntegrityError, match="foreign key"):
        await SqlPoolsRepository(session).record_journal(entry)
