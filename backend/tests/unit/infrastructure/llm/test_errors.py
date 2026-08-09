"""The LLM error hierarchy stays rooted so boundaries can catch one type."""

from procuregraph.infrastructure.llm.errors import (
    EvalBudgetExceededError,
    EvalCorpusError,
    LlmAdapterError,
    LlmOutputInvalidError,
    LlmRefusedError,
    PromptHashMismatchError,
    UnknownRoleError,
)


def test_every_llm_error_is_an_adapter_error():
    for error_type in (
        EvalBudgetExceededError,
        EvalCorpusError,
        LlmOutputInvalidError,
        LlmRefusedError,
        PromptHashMismatchError,
        UnknownRoleError,
    ):
        assert issubclass(error_type, LlmAdapterError)
    assert issubclass(LlmAdapterError, RuntimeError)
