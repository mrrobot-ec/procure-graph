"""Node retry policies: two classes of node, two explicit policies (design/01 §6).

LLM/read/discovery nodes retry bounded, INCLUDING NodeTimeoutError (which is
langgraph's own class, not builtin TimeoutError). Payment and credential nodes
get an explicit single-attempt policy: a timeout there means UNKNOWN and must
route to reconcile_rail_status, never blind-retry (money identity first).
"""

from __future__ import annotations

from typing import Final

from langgraph.errors import NodeTimeoutError
from langgraph.types import RetryPolicy

LLM_RETRY: Final = RetryPolicy(
    max_attempts=3,
    initial_interval=0.1,
    backoff_factor=2.0,
    jitter=False,
    retry_on=(NodeTimeoutError, ConnectionError),
)

NO_RETRY: Final = RetryPolicy(max_attempts=1, retry_on=())
