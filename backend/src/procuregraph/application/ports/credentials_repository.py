from typing import Protocol

from procuregraph.domain.payment.credential import Credential
from procuregraph.domain.shared.ids import PaymentId


class CredentialsRepository(Protocol):
    async def add(self, credential: Credential) -> None: ...

    async def for_proposal(self, proposal_id: PaymentId) -> Credential | None: ...
