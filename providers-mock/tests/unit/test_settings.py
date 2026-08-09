"""Settings.from_env parsing and defaults."""

import pytest

from providers_mock.settings import (
    DEFAULT_FACILITATOR_URL,
    DEFAULT_MOCK_RAIN_URL,
    MissingConfigurationError,
    Settings,
)


def test_defaults_applied_when_only_seller_is_set():
    settings = Settings.from_env({"X402_SELLER_ADDRESS": "0xSeller", "PROVIDERS_MOCK_MEMORY": "1"})
    assert settings.seller_address == "0xSeller"
    assert settings.facilitator_url == DEFAULT_FACILITATOR_URL
    assert settings.mock_rain_url == DEFAULT_MOCK_RAIN_URL
    assert settings.latency_scale == 1.0
    assert settings.database_url is None
    assert settings.memory_replay_store is True


def test_explicit_env_values_win():
    settings = Settings.from_env(
        {
            "X402_SELLER_ADDRESS": "0xSeller",
            "X402_FACILITATOR_URL": "http://facilitator.test",
            "MOCK_RAIN_URL": "http://backend.test/authorize",
            "PROVIDERS_LATENCY_SCALE": "0.25",
            "DATABASE_URL": "postgresql://postgres.test/providers",
            "PROVIDERS_MOCK_MEMORY": "1",
        }
    )
    assert settings.facilitator_url == "http://facilitator.test"
    assert settings.mock_rain_url == "http://backend.test/authorize"
    assert settings.latency_scale == 0.25
    assert settings.database_url == "postgresql://postgres.test/providers"
    assert settings.memory_replay_store is True


def test_missing_seller_address_raises():
    with pytest.raises(MissingConfigurationError):
        Settings.from_env({})


def test_replay_store_configuration_is_required():
    with pytest.raises(MissingConfigurationError, match="DATABASE_URL"):
        Settings.from_env({"X402_SELLER_ADDRESS": "0xSeller"})


def test_only_exact_memory_opt_in_is_accepted():
    with pytest.raises(MissingConfigurationError, match="PROVIDERS_MOCK_MEMORY=1"):
        Settings.from_env({"X402_SELLER_ADDRESS": "0xSeller", "PROVIDERS_MOCK_MEMORY": "true"})
