"""AuditionRunnerPort: run_audition's and verify_outcome's need to invoke an
endpoint over the hidden set and collect what it answered.

Consumer-driven addition to the design/07 §4 table: the graph topology
(design/01 §6) separates "invoke trial endpoint → measure" and the
verification holdout run from x402 payment; both need an unpaid invocation.

The runner is deliberately a dumb transport: it submits tickets and returns the
provider's labels plus the latency IT observed. It never scores anything — the
buyer grades (see `hidden_sets` and `domain/scoring/rubric.py`), so a provider
cannot report its own quality and an adapter cannot invent one.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from procuregraph.application.ports.hidden_sets import HiddenTicket


@dataclass(frozen=True)
class AuditionRun:
    """One invocation of an endpoint over a hidden evaluation set."""

    endpoint_url: str
    dataset_ref: str
    idempotency_key: str
    tickets: tuple[HiddenTicket, ...]


@dataclass(frozen=True)
class AuditionLabels:
    """What a provider answered: one label per ticket it chose to answer."""

    labels: Mapping[str, str]
    latency_ms: int
    """Measured client-side, around the call — never read off the reply."""
    raw_samples: tuple[str, ...] = ()


@dataclass(frozen=True)
class AuditionMeasurement:
    """The graded outcome of an invocation, produced by the buyer's rubric."""

    quality_bp: int
    latency_ms: int
    raw_samples: tuple[str, ...]
    tx_hash: str | None = None
    """Set only for a paid on-chain audition; the settlement's chain evidence."""


@dataclass(frozen=True)
class InvocationFailure:
    """An expected invocation failure, typed as data."""

    stage: str
    reason: str
    retryable: bool


class AuditionRunnerPort(Protocol):
    """Invokes a free/trial/verification endpoint and reports what it answered."""

    async def run(self, request: AuditionRun) -> AuditionLabels | InvocationFailure:
        """Submit the tickets; return the provider's labels or a typed failure."""
        ...


_SAMPLE_LIMIT = 3


def labels_from_results(
    payload: Mapping[str, object], latency_ms: int
) -> AuditionLabels | InvocationFailure:
    """Map a provider reply's `results` rows into ticket_id -> label.

    Shared by both invocation paths — the free/trial HTTP runner and the paid
    x402 receipt — so a provider's wire shape is read in exactly one place and
    the two paths cannot drift into grading different things.
    """
    rows = payload.get("results")
    if not isinstance(rows, list) or not rows:
        return InvocationFailure(stage="measure", reason="no_results_rows", retryable=False)
    labels: dict[str, str] = {}
    samples: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            return InvocationFailure(
                stage="measure", reason="malformed_result_row", retryable=False
            )
        ticket_id = row.get("ticket_id")
        label = row.get("label")
        if not isinstance(ticket_id, str) or not isinstance(label, str):
            return InvocationFailure(
                stage="measure", reason="malformed_result_row", retryable=False
            )
        labels[ticket_id] = label
        if len(samples) < _SAMPLE_LIMIT:
            samples.append(f"{ticket_id} -> {label}")
    return AuditionLabels(labels=labels, latency_ms=latency_ms, raw_samples=tuple(samples))
