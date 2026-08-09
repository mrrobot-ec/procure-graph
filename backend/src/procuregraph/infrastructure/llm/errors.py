"""Typed LLM-adapter errors; vendor exceptions never cross this boundary raw."""

from __future__ import annotations


class LlmAdapterError(RuntimeError):
    """Root of every LLM infrastructure failure."""


class UnknownRoleError(LlmAdapterError):
    """A call referenced a role no prompt is pinned for."""


class PromptHashMismatchError(LlmAdapterError):
    """A prompt file's content hash no longer matches its pinned hash."""


class LlmOutputInvalidError(LlmAdapterError):
    """The model reply violated the strict output contract."""


class SchemaValidationError(LlmAdapterError):
    """A wire schema or one JSON value violates the supported strict subset."""


class LlmRefusedError(LlmAdapterError):
    """The model refused a call whose port contract has no refusal variant."""


class EvalBudgetExceededError(LlmAdapterError):
    """An eval run would exceed (or has exceeded) its call/wall-clock budget."""


class EvalCorpusError(LlmAdapterError):
    """The pinned eval corpora cannot support the requested run."""
