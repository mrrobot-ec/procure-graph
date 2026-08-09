"""MandateCompilerPort: compile_mandate's need to transcribe natural language.

The LLM transcribes; deterministic code (domain Mandate.compile_from)
validates and re-derives every sum — the transcription is never trusted.

The reply is the role's **envelope** (design/05 mandate_compiler wire schema),
not the mandate fields themselves::

    {"mandate": {...} | null, "missing_fields": [...], "ambiguities": [...],
     "confidence": "high" | "medium" | "low", "flags": [...]}

`mandate` is null exactly when the request could not be transcribed into an
outcome contract; the clarification lists say why. Callers unwrap the envelope
— treating it as the mandate itself is what made `POST /missions` answer 422
with eleven invented "must be …" problems (integration report §6).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final, Protocol

MANDATE_KEY: Final = "mandate"
MISSING_FIELDS_KEY: Final = "missing_fields"
AMBIGUITIES_KEY: Final = "ambiguities"


class MandateCompilerPort(Protocol):
    """Transcribes a natural-language request into the compiled-mandate envelope."""

    async def compile(self, nl_request: str) -> Mapping[str, object]:
        """Return the transcription envelope (validated downstream by the domain)."""
        ...
