"""Intent-oriented SQL repository for scoped credentials."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from procuregraph.domain.payment.credential import Credential
from procuregraph.domain.shared.ids import CredentialId, PaymentId
from procuregraph.infrastructure.db import credential_converter
from procuregraph.infrastructure.db.tables import credentials


class SqlCredentialsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._tracked: dict[CredentialId, Credential] = {}

    async def add(self, credential: Credential) -> None:
        await self._session.execute(
            credentials.insert().values(
                **credential_converter.from_domain(credential, datetime.now(UTC))
            )
        )

    async def for_proposal(self, proposal_id: PaymentId) -> Credential | None:
        row = (
            (
                await self._session.execute(
                    select(credentials)
                    .where(credentials.c.proposal_id == proposal_id)
                    .with_for_update()
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        credential = credential_converter.to_domain(row, datetime.now(UTC))
        self._tracked[credential.id] = credential
        return credential

    async def flush(self) -> None:
        for credential in self._tracked.values():
            await self._session.execute(
                update(credentials)
                .where(credentials.c.id == credential.id)
                .values(state=credential.state.value)
            )


__all__ = ["SqlCredentialsRepository"]
