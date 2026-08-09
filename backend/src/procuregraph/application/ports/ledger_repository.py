from typing import Protocol

from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.evidence.ledger import ChainedEvent, LedgerHead
from procuregraph.domain.shared.ids import MissionId


class LedgerHeadRepository(Protocol):
    async def head(self, mission_id: MissionId) -> LedgerHead: ...

    async def append(self, mission_id: MissionId, draft: EventDraft) -> ChainedEvent: ...
