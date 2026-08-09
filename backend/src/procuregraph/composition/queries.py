"""Read-model and mission-control adapter assembly."""

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from procuregraph.infrastructure.db.agent_editor import SqlAgentEditor
from procuregraph.infrastructure.db.attack_simulation import SqlAttackSimulationSwitch
from procuregraph.infrastructure.db.queries.agent_queries import SqlAgentQueries
from procuregraph.infrastructure.db.queries.ledger_queries import SqlLedgerQueries
from procuregraph.infrastructure.db.queries.mission_queries import SqlMissionQueries
from procuregraph.infrastructure.db.queries.prompt_queries import SqlPromptQueries
from procuregraph.infrastructure.db.queries.provider_evidence_queries import (
    SqlProviderEvidenceQueries,
)
from procuregraph.infrastructure.db.queries.provider_queries import SqlProviderQueries


@dataclass(frozen=True)
class QueryBundle:
    missions: SqlMissionQueries
    ledger: SqlLedgerQueries
    prompts: SqlPromptQueries
    providers: SqlProviderQueries
    provider_evidence: SqlProviderEvidenceQueries
    agents: SqlAgentQueries
    agent_editor: SqlAgentEditor
    attack: SqlAttackSimulationSwitch


def build_queries(sessions: async_sessionmaker[AsyncSession]) -> QueryBundle:
    return QueryBundle(
        missions=SqlMissionQueries(sessions),
        ledger=SqlLedgerQueries(sessions),
        prompts=SqlPromptQueries(sessions),
        providers=SqlProviderQueries(sessions),
        provider_evidence=SqlProviderEvidenceQueries(sessions),
        agents=SqlAgentQueries(sessions),
        agent_editor=SqlAgentEditor(sessions),
        attack=SqlAttackSimulationSwitch(sessions),
    )
