"""Audition router behavior beyond the payment protocol (which test_x402_gate covers)."""

import httpx
import pytest
from x402.http.constants import PAYMENT_SIGNATURE_HEADER

from providers_mock.provider_catalog import BUDGETFLOW_AUDITION_PRICE_ATOMIC
from providers_mock.tickets import load_fixture_sets
from tests.conftest import FacilitatorMock
from tests.support.x402_payloads import decode_challenge, payment_signature_for


def audition_body() -> dict:
    audition, _ = load_fixture_sets()
    return {"items": [{"id": item.id, "text": item.text} for item in audition.items]}


@pytest.mark.usefixtures("facilitator")
async def test_budgetflow_offer_prices_at_two_cents(client: httpx.AsyncClient):
    challenge = await client.post("/providers/budgetflow/audition", json=audition_body())
    assert challenge.status_code == 402
    offer = decode_challenge(challenge).accepts[0]
    assert offer.amount == str(BUDGETFLOW_AUDITION_PRICE_ATOMIC)


@pytest.mark.usefixtures("facilitator")
async def test_budgetflow_paid_audition_reports_its_own_profile(client: httpx.AsyncClient):
    url = "/providers/budgetflow/audition"
    challenge = await client.post(url, json=audition_body())
    paid = await client.post(
        url,
        json=audition_body(),
        headers={PAYMENT_SIGNATURE_HEADER: payment_signature_for(challenge, "pay_budgetflow_0001")},
    )
    assert paid.status_code == 200
    body = paid.json()
    assert body["provider"] == "budgetflow"
    assert body["latency_ms"] == 210
    assert len(body["results"]) == 20


async def test_an_empty_batch_is_422_before_any_payment_flow(
    client: httpx.AsyncClient, facilitator: FacilitatorMock
):
    """A provider that answers an empty batch would be graded on silence."""
    response = await client.post("/providers/exactflow/audition", json={"items": []})
    assert response.status_code == 422
    assert facilitator.supported.call_count == 0


async def test_invalid_body_is_422_before_any_payment_flow(
    client: httpx.AsyncClient, facilitator: FacilitatorMock
):
    response = await client.post("/providers/exactflow/audition", json={"wrong": "shape"})
    assert response.status_code == 422
    assert facilitator.supported.call_count == 0
