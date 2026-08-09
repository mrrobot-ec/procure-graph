"""x402 payment-gate protocol tests, driven through the ExactFlow endpoint.

Exit criteria (build-plan Task 3.1): 402-then-paid-200 happy path against a
respx-mocked facilitator, payment-identifier replay, mutate -> 409, and no
caching of failed settlements.
"""

import asyncio
import base64
from dataclasses import replace

import httpx
import pytest
import respx
from x402.http.constants import (
    PAYMENT_REQUIRED_HEADER,
    PAYMENT_RESPONSE_HEADER,
    PAYMENT_SIGNATURE_HEADER,
)
from x402.http.utils import decode_payment_response_header, encode_payment_signature_header
from x402.schemas.v1 import PaymentPayloadV1

from providers_mock.app import create_app
from providers_mock.dedup.postgres import PostgresReplayStore
from providers_mock.provider_catalog import EXACTFLOW_AUDITION_PRICE_ATOMIC
from providers_mock.tickets import load_fixture_sets
from providers_mock.x402_gate import MONAD_TESTNET, USDC_MONAD_TESTNET
from tests.conftest import (
    FACILITATOR_URL,
    SELLER_ADDRESS,
    SETTLE_SUCCESS,
    SUPPORTED_RESPONSE,
    FacilitatorMock,
)
from tests.support.x402_payloads import decode_challenge, payment_signature_for

AUDITION_URL = "/providers/exactflow/audition"
PAYMENT_ID = "pay_0123456789abcdef"


def audition_body() -> dict:
    audition, _ = load_fixture_sets()
    return {"items": [{"id": item.id, "text": item.text} for item in audition.items]}


@pytest.mark.usefixtures("facilitator")
async def test_missing_payment_returns_402_challenge(client: httpx.AsyncClient):
    response = await client.post(AUDITION_URL, json=audition_body())
    assert response.status_code == 402
    required = decode_challenge(response)
    offer = required.accepts[0]
    assert offer.scheme == "exact"
    assert offer.network == MONAD_TESTNET
    assert offer.asset == USDC_MONAD_TESTNET
    assert offer.amount == str(EXACTFLOW_AUDITION_PRICE_ATOMIC)
    assert offer.pay_to == SELLER_ADDRESS
    assert offer.extra is not None
    assert offer.extra["name"] == "USDC"
    assert offer.extra["version"] == "2"
    assert required.extensions is not None
    assert required.extensions["payment-identifier"]["info"]["required"] is True
    assert response.json()["x402Version"] == 2


async def test_402_then_paid_200_happy_path(
    client: httpx.AsyncClient, facilitator: FacilitatorMock
):
    challenge = await client.post(AUDITION_URL, json=audition_body())
    header = payment_signature_for(challenge, PAYMENT_ID)
    paid = await client.post(
        AUDITION_URL, json=audition_body(), headers={PAYMENT_SIGNATURE_HEADER: header}
    )
    assert paid.status_code == 200
    body = paid.json()
    assert body["provider"] == "exactflow"
    assert body["latency_ms"] == 430
    assert len(body["results"]) == 20
    settle = decode_payment_response_header(paid.headers[PAYMENT_RESPONSE_HEADER])
    assert settle.success is True
    assert settle.transaction == "0x" + "ab" * 32
    assert facilitator.verify.call_count == 1
    assert facilitator.settle.call_count == 1


async def test_dedup_replay_returns_cached_response_without_new_facilitator_calls(
    client: httpx.AsyncClient, facilitator: FacilitatorMock
):
    challenge = await client.post(AUDITION_URL, json=audition_body())
    header = payment_signature_for(challenge, PAYMENT_ID)
    first = await client.post(
        AUDITION_URL, json=audition_body(), headers={PAYMENT_SIGNATURE_HEADER: header}
    )
    replay = await client.post(
        AUDITION_URL, json=audition_body(), headers={PAYMENT_SIGNATURE_HEADER: header}
    )
    assert replay.status_code == 200
    assert replay.json() == first.json()
    assert replay.headers[PAYMENT_RESPONSE_HEADER] == first.headers[PAYMENT_RESPONSE_HEADER]
    assert facilitator.verify.call_count == 1  # verify not re-run
    assert facilitator.settle.call_count == 1  # settle not re-run


async def test_dedup_same_id_different_payload_conflicts_409(
    client: httpx.AsyncClient, facilitator: FacilitatorMock
):
    challenge = await client.post(AUDITION_URL, json=audition_body())
    header = payment_signature_for(challenge, PAYMENT_ID)
    await client.post(
        AUDITION_URL, json=audition_body(), headers={PAYMENT_SIGNATURE_HEADER: header}
    )
    mutated = payment_signature_for(challenge, PAYMENT_ID, nonce="0x" + "33" * 32)
    conflict = await client.post(
        AUDITION_URL, json=audition_body(), headers={PAYMENT_SIGNATURE_HEADER: mutated}
    )
    assert conflict.status_code == 409
    assert facilitator.verify.call_count == 1
    assert facilitator.settle.call_count == 1


async def test_postgres_claim_allows_exactly_one_multi_instance_execution(
    settings, app_rw_dsn: str, facilitator: FacilitatorMock
) -> None:
    stores = (PostgresReplayStore(app_rw_dsn), PostgresReplayStore(app_rw_dsn))
    apps = (
        create_app(settings=replace(settings, latency_scale=0.1), store=stores[0]),
        create_app(settings=replace(settings, latency_scale=0.1), store=stores[1]),
    )
    transports = (httpx.ASGITransport(app=apps[0]), httpx.ASGITransport(app=apps[1]))
    try:
        async with (
            httpx.AsyncClient(
                transport=transports[0], base_url="http://provider-a.test"
            ) as first_client,
            httpx.AsyncClient(
                transport=transports[1], base_url="http://provider-b.test"
            ) as second_client,
        ):
            challenge = await first_client.post(AUDITION_URL, json=audition_body())
            header = payment_signature_for(challenge, "pay_multi_instance")
            responses = await asyncio.gather(
                first_client.post(
                    AUDITION_URL,
                    json=audition_body(),
                    headers={PAYMENT_SIGNATURE_HEADER: header},
                ),
                second_client.post(
                    AUDITION_URL,
                    json=audition_body(),
                    headers={PAYMENT_SIGNATURE_HEADER: header},
                ),
            )
            retry = await second_client.post(
                AUDITION_URL,
                json=audition_body(),
                headers={PAYMENT_SIGNATURE_HEADER: header},
            )
    finally:
        await asyncio.gather(*(store.close() for store in stores))

    winner = next(response for response in responses if response.status_code == 200)
    follower = next(response for response in responses if response.status_code == 409)
    assert follower.json()["error"] == "payment-identifier is in progress; retry later"
    assert follower.headers["Retry-After"] == "1"
    assert retry.status_code == 200
    assert retry.json() == winner.json()
    assert facilitator.verify.call_count == 1
    assert facilitator.settle.call_count == 1


@pytest.mark.usefixtures("facilitator")
async def test_missing_payment_identifier_is_400(client: httpx.AsyncClient):
    challenge = await client.post(AUDITION_URL, json=audition_body())
    header = payment_signature_for(challenge, payment_id=None)
    response = await client.post(
        AUDITION_URL, json=audition_body(), headers={PAYMENT_SIGNATURE_HEADER: header}
    )
    assert response.status_code == 400


@pytest.mark.usefixtures("facilitator")
async def test_invalid_payment_identifier_is_400(client: httpx.AsyncClient):
    challenge = await client.post(AUDITION_URL, json=audition_body())
    header = payment_signature_for(challenge, payment_id="short")  # below 16-char minimum
    response = await client.post(
        AUDITION_URL, json=audition_body(), headers={PAYMENT_SIGNATURE_HEADER: header}
    )
    assert response.status_code == 400


@pytest.mark.usefixtures("facilitator")
async def test_malformed_signature_header_rechallenges_402(client: httpx.AsyncClient):
    response = await client.post(
        AUDITION_URL,
        json=audition_body(),
        headers={PAYMENT_SIGNATURE_HEADER: base64.b64encode(b"not json").decode()},
    )
    assert response.status_code == 402
    assert PAYMENT_REQUIRED_HEADER in response.headers


@pytest.mark.usefixtures("facilitator")
async def test_v1_payload_rechallenges_402(client: httpx.AsyncClient):
    v1 = PaymentPayloadV1(scheme="exact", network=MONAD_TESTNET, payload={"sig": "0x11"})
    response = await client.post(
        AUDITION_URL,
        json=audition_body(),
        headers={PAYMENT_SIGNATURE_HEADER: encode_payment_signature_header(v1)},
    )
    assert response.status_code == 402


async def test_facilitator_rejection_rechallenges_402_with_reason(
    client: httpx.AsyncClient, respx_mock: respx.MockRouter
):
    respx_mock.get(f"{FACILITATOR_URL}/supported").respond(200, json=SUPPORTED_RESPONSE)
    respx_mock.post(f"{FACILITATOR_URL}/verify").respond(
        200, json={"isValid": False, "invalidReason": "insufficient_funds"}
    )
    challenge = await client.post(AUDITION_URL, json=audition_body())
    header = payment_signature_for(challenge, PAYMENT_ID)
    response = await client.post(
        AUDITION_URL, json=audition_body(), headers={PAYMENT_SIGNATURE_HEADER: header}
    )
    assert response.status_code == 402
    assert "insufficient_funds" in response.json()["error"]


async def test_settle_failure_is_402_and_not_cached(
    client: httpx.AsyncClient, respx_mock: respx.MockRouter
):
    respx_mock.get(f"{FACILITATOR_URL}/supported").respond(200, json=SUPPORTED_RESPONSE)
    respx_mock.post(f"{FACILITATOR_URL}/verify").respond(
        200, json={"isValid": True, "payer": "0xPayer"}
    )
    settle_route = respx_mock.post(f"{FACILITATOR_URL}/settle").respond(
        200,
        json={
            "success": False,
            "errorReason": "settle_exceeded_timeout",
            "transaction": "",
            "network": MONAD_TESTNET,
        },
    )
    challenge = await client.post(AUDITION_URL, json=audition_body())
    header = payment_signature_for(challenge, PAYMENT_ID)
    failed = await client.post(
        AUDITION_URL, json=audition_body(), headers={PAYMENT_SIGNATURE_HEADER: header}
    )
    assert failed.status_code == 402
    settle = decode_payment_response_header(failed.headers[PAYMENT_RESPONSE_HEADER])
    assert settle.success is False

    # Not cached: flip the facilitator to success and the SAME payload settles.
    settle_route.respond(200, json=SETTLE_SUCCESS)
    retried = await client.post(
        AUDITION_URL, json=audition_body(), headers={PAYMENT_SIGNATURE_HEADER: header}
    )
    assert retried.status_code == 200


@pytest.mark.usefixtures("facilitator")
async def test_deterministic_paid_outputs_across_payments(client: httpx.AsyncClient):
    challenge = await client.post(AUDITION_URL, json=audition_body())
    first = await client.post(
        AUDITION_URL,
        json=audition_body(),
        headers={PAYMENT_SIGNATURE_HEADER: payment_signature_for(challenge, PAYMENT_ID)},
    )
    second = await client.post(
        AUDITION_URL,
        json=audition_body(),
        headers={
            PAYMENT_SIGNATURE_HEADER: payment_signature_for(
                challenge, "pay_fedcba9876543210", nonce="0x" + "44" * 32
            )
        },
    )
    assert first.json()["results"] == second.json()["results"]


async def test_second_request_reuses_initialized_server(
    client: httpx.AsyncClient, facilitator: FacilitatorMock
):
    await client.post(AUDITION_URL, json=audition_body())
    await client.post(AUDITION_URL, json=audition_body())
    assert facilitator.supported.call_count == 1  # lazy init ran once for this gate


async def test_concurrent_first_requests_share_off_thread_initialization(
    client: httpx.AsyncClient, facilitator: FacilitatorMock
):
    first, second = await asyncio.gather(
        client.post(AUDITION_URL, json=audition_body()),
        client.post(AUDITION_URL, json=audition_body()),
    )

    assert first.status_code == second.status_code == 402
    assert facilitator.supported.call_count == 1
