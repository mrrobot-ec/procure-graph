"""REST routers for ProcureGraph's application surfaces."""

from procuregraph.interfaces.api.routers.agents import router as agents_router
from procuregraph.interfaces.api.routers.ledger import router as ledger_router
from procuregraph.interfaces.api.routers.missions import router as missions_router
from procuregraph.interfaces.api.routers.prompt_versions import router as prompt_versions_router
from procuregraph.interfaces.api.routers.providers import router as providers_router

__all__ = [
    "agents_router",
    "ledger_router",
    "missions_router",
    "prompt_versions_router",
    "providers_router",
]
