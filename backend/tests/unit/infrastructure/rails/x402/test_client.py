from __future__ import annotations

import base64
import json

import httpx
import pytest
from conftest import (
    PAYMENT_ID,
    RecordingSigner,
    challenge_header,
)
from x402.http.utils import decode_payment_signature_header
from x402.schemas import PaymentPayload, SettleRequest

from procuregraph.infrastructure.rails.x402.client import (
    FacilitatorClient,
    facilitator_urls_from_env,
    select_facilitator,
)
from procuregraph.infrastructure.rails.x402.mock_facilitator import LocalMockFacilitator
from procuregraph.infrastructure.rails.x402.payload import (
    PreparedPayload,
    parse_payment_challenge,
)


def prepared_payload() -> PreparedPayload:
    signature = RecordingSigner().sign(parse_payment_challenge(challenge_header()), PAYMENT_ID)
    return PreparedPayload(PAYMENT_ID, "digest", signature, 1)


@pytest.mark.asyncio
async def test_local_mock_facilitator_supported_verify_settle_and_replay() -> None:
    app = LocalMockFacilitator()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport) as http:
        client = FacilitatorClient(http, "http://mock.test")
        supported = await client.supported()
        verified = await client.verify(prepared_payload())
        settled = await client.settle(prepared_payload())
        replay = await client.settle(prepared_payload())
        after_settle = await client.verify(prepared_payload())

    assert supported is not None
    assert [(kind.scheme, kind.network) for kind in supported.kinds] == [("exact", "eip155:10143")]
    assert verified is not None and verified.is_valid
    assert settled is not None and settled.success
    assert replay == settled
    assert after_settle is not None and not after_settle.is_valid
    assert after_settle.invalid_reason == "nonce_already_used"
    assert after_settle.extra == {"transaction": settled.transaction}


@pytest.mark.asyncio
async def test_mock_rejects_duplicate_identifier_with_mutated_payload() -> None:
    prepared = prepared_payload()
    payload = decode_payment_signature_header(prepared.signature_header.decode())
    assert isinstance(payload, PaymentPayload)
    body = SettleRequest(
        x402_version=2,
        payment_payload=payload,
        payment_requirements=payload.accepted,
    ).model_dump(by_alias=True)
    app = LocalMockFacilitator()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://mock.test") as http:
        first = await http.post("/settle", json=body)
        body["paymentPayload"]["payload"]["signature"] = "0xmutated"
        conflict = await http.post("/settle", json=body)
        missing = await http.post("/verify", json={"paymentPayload": {}})
        malformed = await http.post(
            "/verify", content=b"not-json", headers={"content-type": "application/json"}
        )

    assert first.status_code == 200
    assert conflict.status_code == 409
    assert missing.status_code == 400
    assert malformed.status_code == 400


@pytest.mark.asyncio
async def test_facilitator_client_maps_transport_and_http_errors_to_unavailable(
    respx_mock,
) -> None:
    respx_mock.get("https://fac.test/supported").mock(side_effect=httpx.ReadTimeout("slow"))
    respx_mock.post("https://fac.test/verify").mock(return_value=httpx.Response(503))
    respx_mock.post("https://fac.test/settle").mock(side_effect=httpx.ConnectError("down"))
    async with httpx.AsyncClient() as http:
        client = FacilitatorClient(http, "https://fac.test/")
        assert await client.supported() is None
        assert await client.verify(prepared_payload()) is None
        assert await client.settle(prepared_payload()) is None


@pytest.mark.asyncio
async def test_facilitator_client_rejects_prepared_v1_payload() -> None:
    raw = json.dumps(
        {"x402Version": 1, "scheme": "exact", "network": "eip155:10143", "payload": {}}
    ).encode()
    prepared = PreparedPayload(PAYMENT_ID, "digest", base64.b64encode(raw), 1)
    async with httpx.AsyncClient() as http:
        assert await FacilitatorClient(http, "https://fac.test").verify(prepared) is None


def test_facilitator_url_ladder_uses_env_and_deduplicates() -> None:
    defaults = facilitator_urls_from_env({})
    configured = facilitator_urls_from_env(
        {
            "X402_FACILITATOR_URL": "https://official.test/",
            "X402_SELF_HOSTED_FACILITATOR_URL": "https://self.test",
            "X402_MOCK_FACILITATOR_URL": "https://self.test/",
        }
    )

    assert defaults == (
        "https://x402-facilitator.molandak.org",
        "http://x402-facilitator:8080",
        "http://x402-mock:8080",
    )
    assert configured == ("https://official.test", "https://self.test")


@pytest.mark.asyncio
async def test_ladder_selects_first_reachable_supported_rung(respx_mock) -> None:
    respx_mock.get("https://official.test/supported").mock(side_effect=httpx.ConnectError("down"))
    respx_mock.get("https://self.test/supported").mock(
        return_value=httpx.Response(
            200,
            json={
                "kinds": [{"x402Version": 2, "scheme": "exact", "network": "eip155:1"}],
                "extensions": [],
                "signers": {},
            },
        )
    )
    respx_mock.get("https://mock.test/supported").mock(
        return_value=httpx.Response(
            200,
            json={
                "kinds": [
                    {
                        "x402Version": 2,
                        "scheme": "exact",
                        "network": "eip155:10143",
                    }
                ],
                "extensions": [],
                "signers": {},
            },
        )
    )
    async with httpx.AsyncClient() as http:
        selected = await select_facilitator(
            http, ("https://official.test", "https://self.test", "https://mock.test")
        )

    assert selected is not None
    assert selected.url == "https://mock.test"


@pytest.mark.asyncio
async def test_ladder_returns_none_when_no_rung_is_compatible(respx_mock) -> None:
    respx_mock.get("https://only.test/supported").mock(
        return_value=httpx.Response(200, json={"kinds": [], "extensions": [], "signers": {}})
    )
    async with httpx.AsyncClient() as http:
        assert await select_facilitator(http, ("https://only.test",)) is None


@pytest.mark.asyncio
async def test_mock_validates_nested_identifier_and_canned_fallbacks() -> None:
    def payment_payload(payment_id: object, **overrides: object) -> dict[str, object]:
        payload: dict[str, object] = {
            "extensions": {"payment-identifier": {"info": {"required": True, "id": payment_id}}},
            "payload": {"authorization": {"from": 7}},
        }
        payload.update(overrides)
        return payload

    invalid_bodies = [
        [],
        {},
        {"paymentPayload": {}},
        {"paymentPayload": {"extensions": {}}},
        {"paymentPayload": {"extensions": {"payment-identifier": "bad"}}},
        {"paymentPayload": {"extensions": {"payment-identifier": {"info": "bad"}}}},
        {"paymentPayload": payment_payload(7)},
    ]
    valid_bodies = [
        {"paymentPayload": payment_payload("pay_missing_inner", payload="bad")},
        {
            "paymentPayload": payment_payload(
                "pay_missing_authorization", payload={"authorization": "bad"}
            )
        },
        {"paymentPayload": payment_payload("pay_non_string_payer")},
    ]
    app = LocalMockFacilitator()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://mock.test"
    ) as http:
        invalid = [await http.post("/verify", json=body) for body in invalid_bodies]
        valid = [await http.post("/settle", json=body) for body in valid_bodies]

    assert all(response.status_code == 400 for response in invalid)
    assert all(response.status_code == 200 for response in valid)
    assert all(response.json()["payer"] == "" for response in valid)
    assert all(response.json()["network"] == "eip155:10143" for response in valid)
    assert all(response.json()["amount"] == "0" for response in valid)
