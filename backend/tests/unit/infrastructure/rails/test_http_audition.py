"""HttpAuditionRunner: expected provider failures are data, never exceptions."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from procuregraph.application.ports.audition_runner import (
    AuditionLabels,
    AuditionRun,
    InvocationFailure,
)
from procuregraph.application.ports.hidden_sets import HiddenTicket
from procuregraph.infrastructure.rails.http_audition import HttpAuditionRunner

RUN = AuditionRun(
    endpoint_url="http://provider.test/audition",
    dataset_ref="audition-set-v1",
    idempotency_key="audition:1",
    tickets=(HiddenTicket(id="1", text="invoice charged twice"),),
)


class SteppingClock:
    def __init__(self) -> None:
        self._calls = 0

    def now(self) -> datetime:
        instant = datetime(2026, 8, 4, tzinfo=UTC) + timedelta(milliseconds=1200 * self._calls)
        self._calls += 1
        return instant


def runner_returning(handler: object) -> HttpAuditionRunner:
    transport = httpx.MockTransport(handler)  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
    return HttpAuditionRunner(httpx.AsyncClient(transport=transport), SteppingClock())


async def test_a_label_reply_is_mapped_and_timed_client_side() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Idempotency-Key"] == "audition:1"
        assert json.loads(request.content) == {
            "dataset_ref": "audition-set-v1",
            "items": [{"id": "1", "text": "invoice charged twice"}],
        }
        return httpx.Response(
            200,
            json={
                "quality_bp": 1,
                "latency_ms": 999_999,
                "results": [{"ticket_id": "1", "label": "billing"}],
            },
        )

    result = await runner_returning(handler).run(RUN)

    assert result == AuditionLabels(
        labels={"1": "billing"}, latency_ms=1200, raw_samples=("1 -> billing",)
    )


async def test_a_score_only_reply_is_a_typed_failure() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, json={"quality_bp": 9600, "latency_ms": 1200})

    result = await runner_returning(handler).run(RUN)

    assert isinstance(result, InvocationFailure)
    assert result.reason == "no_results_rows"
    assert result.retryable is False


async def test_invalid_json_is_a_failure() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, content=b"not-json")

    result = await runner_returning(handler).run(RUN)

    assert isinstance(result, InvocationFailure)
    assert result.reason == "invalid_json_reply"


async def test_a_non_object_reply_is_a_failure() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, json=[1, 2, 3])

    result = await runner_returning(handler).run(RUN)

    assert isinstance(result, InvocationFailure)
    assert result.reason == "non_object_reply"


@pytest.mark.parametrize(("status", "retryable"), [(500, True), (404, False)])
async def test_http_errors_carry_their_retryability(status: int, retryable: bool) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(status)

    result = await runner_returning(handler).run(RUN)

    assert isinstance(result, InvocationFailure)
    assert result.reason == f"http_{status}"
    assert result.retryable is retryable


async def test_a_transport_error_is_retryable_data() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    result = await runner_returning(handler).run(RUN)

    assert isinstance(result, InvocationFailure)
    assert result.reason == "ConnectError"
    assert result.retryable is True
