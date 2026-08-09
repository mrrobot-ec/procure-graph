"""Agent registry capability: create, generate, gate-activate, freeze."""

from procuregraph.application.agents.activate_prompt_version import (
    ActivatePromptVersion,
    ActivatePromptVersionCommand,
    ActivatePromptVersionResult,
)
from procuregraph.application.agents.create_agent import (
    CreateAgent,
    CreateAgentCommand,
    CreateAgentResult,
)
from procuregraph.application.agents.freeze_agent import (
    FreezeAgent,
    FreezeAgentCommand,
    FreezeAgentResult,
)
from procuregraph.application.agents.generate_prompt_version import (
    BOILERPLATE,
    GeneratePromptVersion,
    GeneratePromptVersionCommand,
    GeneratePromptVersionResult,
    boilerplate_hash,
)

__all__ = [
    "BOILERPLATE",
    "ActivatePromptVersion",
    "ActivatePromptVersionCommand",
    "ActivatePromptVersionResult",
    "CreateAgent",
    "CreateAgentCommand",
    "CreateAgentResult",
    "FreezeAgent",
    "FreezeAgentCommand",
    "FreezeAgentResult",
    "GeneratePromptVersion",
    "GeneratePromptVersionCommand",
    "GeneratePromptVersionResult",
    "boilerplate_hash",
]
