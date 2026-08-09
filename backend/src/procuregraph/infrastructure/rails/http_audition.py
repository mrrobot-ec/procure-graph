"""HttpAuditionRunner: submit the hidden tickets and read back the labels.

The adapter is a transport and nothing more. It POSTs the buyer's tickets
(without expected labels — that is what makes the audition blind), times the
call itself, and maps the reply's per-ticket `results` into the port's label
mapping. Grading happens in the use case under the buyer's rubric, so no
number on the final screen can originate from a provider or from here.
"""

from __future__ import annotations

from typing import Final

import httpx

from procuregraph.application.ports.audition_runner import (
    AuditionLabels,
    AuditionRun,
    InvocationFailure,
    labels_from_results,
)
from procuregraph.domain.shared.clock import Clock, elapsed_ms

_SERVER_ERROR: Final = 500
_CLIENT_ERROR: Final = 400


class HttpAuditionRunner:
    """Calls a provider's free/trial endpoint and reports its labels."""

    def __init__(self, http: httpx.AsyncClient, clock: Clock) -> None:
        self._http = http
        self._clock = clock

    async def run(self, run: AuditionRun) -> AuditionLabels | InvocationFailure:
        """POST the tickets; expected failures are data, never raises."""
        started = self._clock.now()
        try:
            response = await self._http.post(
                run.endpoint_url,
                json={
                    "dataset_ref": run.dataset_ref,
                    "items": [{"id": ticket.id, "text": ticket.text} for ticket in run.tickets],
                },
                headers={"Idempotency-Key": run.idempotency_key},
            )
        except httpx.HTTPError as error:
            return InvocationFailure(stage="invoke", reason=type(error).__name__, retryable=True)
        latency_ms = elapsed_ms(self._clock, started)
        if response.status_code >= _SERVER_ERROR:
            return InvocationFailure(
                stage="invoke", reason=f"http_{response.status_code}", retryable=True
            )
        if response.status_code >= _CLIENT_ERROR:
            return InvocationFailure(
                stage="invoke", reason=f"http_{response.status_code}", retryable=False
            )
        try:
            body = response.json()
        except ValueError:
            return InvocationFailure(stage="measure", reason="invalid_json_reply", retryable=False)
        if not isinstance(body, dict):
            return InvocationFailure(stage="measure", reason="non_object_reply", retryable=False)
        return labels_from_results(body, latency_ms)


__all__ = ["HttpAuditionRunner"]
