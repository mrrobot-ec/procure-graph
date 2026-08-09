"""The two explicit node retry classes (design/01 §6 timeout correction)."""

from langgraph.errors import NodeTimeoutError

from procuregraph.infrastructure.graph.retry import LLM_RETRY, NO_RETRY


def test_llm_nodes_retry_bounded_including_node_timeout() -> None:
    assert LLM_RETRY.max_attempts == 3
    assert NodeTimeoutError in tuple(LLM_RETRY.retry_on)  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
    assert LLM_RETRY.jitter is False


def test_payment_nodes_get_the_explicit_single_attempt_policy() -> None:
    assert NO_RETRY.max_attempts == 1
    assert tuple(NO_RETRY.retry_on) == ()  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
