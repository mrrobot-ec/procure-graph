"""The live factory returns the same four ports and owns shutdown."""

from typing import ClassVar

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from procuregraph.infrastructure.rails.rain.live.card_adapter import (
    LiveRainCardAdapter,
    LiveRainScopedRollbackAdapter,
    LiveRainUnsupportedRollbackAdapter,
)
from procuregraph.infrastructure.rails.rain.live.factory import build_live_rain
from procuregraph.infrastructure.rails.rain.live.webhook_verifier import (
    LiveRainWebhookVerifier,
)
from procuregraph.infrastructure.rails.rain.merchant_adapter import MerchantProfile


class Settings:
    mock_rain_enabled = False
    payload_secret = b"test-secret"
    environ: ClassVar[dict[str, str]] = {
        "RAIN_API_BASE_URL": "https://rain.test",
        "RAIN_API_KEY": "key",
        "RAIN_USER_ID": "user",
        "RAIN_COMPANY_ID": "company",
        "RAIN_PRODUCT_ID": "product",
        "RAIN_WEBHOOK_SECRET": "secret",
    }


async def test_factory_returns_four_substitutable_ports_and_closes() -> None:
    ports = build_live_rain(
        Settings(), transport=httpx.MockTransport(lambda _request: httpx.Response(200, json=[]))
    )

    assert ports.card_issuance is ports.adapter
    assert ports.card_lifecycle is ports.adapter
    assert ports.card_transactions is ports.adapter
    assert ports.compensation_lifecycle is ports.adapter
    assert isinstance(ports.card_rollback, LiveRainUnsupportedRollbackAdapter)
    assert isinstance(ports.adapter, LiveRainCardAdapter)
    assert isinstance(ports.webhook_verifier, LiveRainWebhookVerifier)
    assert ports.config.api_key == "key"
    await ports.aclose()


def test_factory_rejects_mock_mode() -> None:
    settings = Settings()
    settings.mock_rain_enabled = True

    with pytest.raises(ValueError, match="MOCK_RAIN_ENABLED=0"):
        build_live_rain(settings)


async def test_factory_builds_scoped_sandbox_session_and_simulator(tmp_path) -> None:
    public_key = rsa.generate_private_key(public_exponent=65537, key_size=2048).public_key()
    key_path = tmp_path / "rain.pem"
    key_path.write_bytes(
        public_key.public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )

    class ScopedSettings:
        mock_rain_enabled = False
        payload_secret = b"test-secret"
        environ: ClassVar[dict[str, str]] = {
            "LIVE_RAIN_SANDBOX": "1",
            "RAIN_API_KEY": "key",
            "RAIN_USER_ID": "user",
            "RAIN_SESSIONID_PUBLIC_KEY_PATH": str(key_path),
        }

    ports = build_live_rain(
        ScopedSettings(),
        merchants={"legacybatch": MerchantProfile("LegacyBatch", "7372")},
        transport=httpx.MockTransport(lambda _request: httpx.Response(200, json=[])),
    )
    try:
        assert ports.config.scoped_sandbox_mode is True
        assert ports.simulator is not None
        assert ports.compensation_lifecycle is ports.adapter
        assert isinstance(ports.card_rollback, LiveRainScopedRollbackAdapter)
    finally:
        await ports.aclose()
