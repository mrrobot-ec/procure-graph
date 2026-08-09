"""PromptGeneratorPort: the agent registry's need to draft prompt sections.

The LLM drafts ROLE/CONTEXT/INSTRUCTIONS/EXAMPLES only; the security block,
no-spend clause, and output contract are injected by code, never generated.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class PromptSpec:
    """The (untrusted) user intent a candidate prompt is generated from."""

    agent_name: str
    description: str
    rules: tuple[str, ...]


@dataclass(frozen=True)
class CandidateSections:
    """The generated sections; boilerplate is deliberately absent."""

    role: str
    context: str
    instructions: str
    examples: tuple[str, ...]


class PromptGeneratorPort(Protocol):
    """Generates candidate prompt sections from a spec."""

    async def generate(self, spec: PromptSpec) -> CandidateSections:
        """Return drafted sections (each re-validated by code downstream)."""
        ...
