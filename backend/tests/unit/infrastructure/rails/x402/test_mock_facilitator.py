from __future__ import annotations

import httpx
import pytest

from procuregraph.infrastructure.rails.x402.mock_facilitator import LocalMockFacilitator


@pytest.mark.asyncio
async def test_supported_contract_advertises_only_v2_exact_monad() -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=LocalMockFacilitator()),
        base_url="http://mock.test",
    ) as http:
        response = await http.get("/supported")

    assert response.status_code == 200
    assert response.json()["kinds"] == [
        {"x402Version": 2, "scheme": "exact", "network": "eip155:10143"}
    ]
    assert response.json()["extensions"] == ["payment-identifier"]
