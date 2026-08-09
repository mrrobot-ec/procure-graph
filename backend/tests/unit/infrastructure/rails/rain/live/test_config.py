"""Live Rain configuration reads the full inventory and fails closed."""

import pytest

from procuregraph.infrastructure.rails.rain.live.config import RainLiveConfig


def complete_environment() -> dict[str, str]:
    return {
        "RAIN_API_BASE_URL": "https://rain.test/v1/issuing/",
        "RAIN_API_KEY": " key ",
        "RAIN_USER_ID": " user ",
        "RAIN_COMPANY_ID": " company ",
        "RAIN_PRODUCT_ID": " product ",
        "RAIN_PRODUCT_REF": " ref ",
        "RAIN_WEBHOOK_SECRET": " secret ",
        "RAIN_WEBHOOK_SIGNATURE_HEADER": "X-Signature",
        "RAIN_WEBHOOK_TIMESTAMP_HEADER": "X-Timestamp",
        "RAIN_WEBHOOK_ALGORITHM": "HMAC-SHA512",
        "RAIN_WEBHOOK_TOLERANCE_SECONDS": "60",
        "RAIN_IDEMPOTENCY_HEADER": "Idem-Key",
        "RAIN_HTTP_TIMEOUT_SECONDS": "2.5",
        "RAIN_AUTHORIZATION_SIMULATOR_URL": "https://rain.test/authorize",
        "RAIN_CONFORMANCE_ALLOWED_MERCHANT_ID": " allowed ",
        "RAIN_CONFORMANCE_MISMATCH_MERCHANT_ID": " mismatch ",
    }


def test_complete_inventory_is_normalized() -> None:
    config = RainLiveConfig.from_mapping(complete_environment(), live_mode=True)

    assert config.api_base_url == "https://rain.test/v1/issuing"
    assert config.api_key == "key"
    assert config.user_id == "user"
    assert config.company_id == "company"
    assert config.product_id == "product"
    assert config.product_ref == "ref"
    assert config.webhook_secret == "secret"  # noqa: S105  # test-only HMAC input
    assert config.webhook_algorithm == "hmac-sha512"
    assert config.webhook_tolerance_seconds == 60
    assert config.http_timeout_seconds == 2.5
    assert config.authorization_simulator_url.endswith("/authorize")
    assert config.conformance_allowed_merchant_id == "allowed"
    assert config.conformance_mismatch_merchant_id == "mismatch"


def test_mock_mode_permits_an_empty_credential_inventory_and_uses_defaults() -> None:
    config = RainLiveConfig.from_mapping({}, live_mode=False)

    assert config.api_base_url.startswith("https://api-dev.raincards.xyz")
    assert config.webhook_signature_header == "X-Rain-Signature"
    assert config.webhook_timestamp_header == "X-Rain-Timestamp"
    assert config.webhook_algorithm == "hmac-sha256"
    assert config.idempotency_header == "Idempotency-Key"


def test_scoped_sandbox_needs_only_key_user_and_public_key(tmp_path) -> None:
    public_key = tmp_path / "rain.pem"
    public_key.write_text("public test fixture")
    config = RainLiveConfig.from_mapping(
        {
            "LIVE_RAIN_SANDBOX": "yes",
            "RAIN_API_BASE_URL": "https://rain.test/v1/issuing/",
            "RAIN_API_KEY": "key",
            "RAIN_USER_ID": "user",
            "RAIN_TEAM_ID": "team",
            "RAIN_COLLATERAL_CONTRACT_ID": "contract",
            "RAIN_SESSIONID_PUBLIC_KEY_PATH": str(public_key),
        },
        live_mode=True,
    )

    assert config.api_base_url == "https://rain.test/v1"
    assert config.scoped_sandbox_mode is True
    assert config.team_id == "team"
    assert config.collateral_contract_id == "contract"
    assert config.company_id == ""


def test_scoped_sandbox_requires_key_user_and_readable_public_key(tmp_path) -> None:
    environment = {
        "LIVE_RAIN_SANDBOX": "1",
        "RAIN_API_KEY": "",
        "RAIN_USER_ID": "",
        "RAIN_SESSIONID_PUBLIC_KEY_PATH": str(tmp_path / "missing.pem"),
    }
    with pytest.raises(ValueError, match="RAIN_API_KEY, RAIN_USER_ID"):
        RainLiveConfig.from_mapping(environment, live_mode=True)

    environment.update({"RAIN_API_KEY": "key", "RAIN_USER_ID": "user"})
    with pytest.raises(ValueError, match="SESSIONID_PUBLIC_KEY_PATH"):
        RainLiveConfig.from_mapping(environment, live_mode=True)


def test_boolean_flags_reject_unknown_values() -> None:
    environment = complete_environment()
    environment["LIVE_RAIN_SANDBOX"] = "tru"

    with pytest.raises(ValueError, match="LIVE_RAIN_SANDBOX"):
        RainLiveConfig.from_mapping(environment, live_mode=False)


def test_boolean_flags_accept_explicit_false_values() -> None:
    environment = {
        **complete_environment(),
        "LIVE_RAIN_SANDBOX": "off",
    }

    config = RainLiveConfig.from_mapping(environment, live_mode=False)

    assert config.scoped_sandbox_mode is False


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("RAIN_WEBHOOK_ALGORITHM", "md5", "ALGORITHM"),
        ("RAIN_WEBHOOK_SIGNATURE_HEADER", " ", "header names"),
        ("RAIN_WEBHOOK_TIMESTAMP_HEADER", " ", "header names"),
        ("RAIN_IDEMPOTENCY_HEADER", " ", "IDEMPOTENCY_HEADER"),
        ("RAIN_API_BASE_URL", "not-a-url", "absolute"),
        ("RAIN_API_BASE_URL", "ftp://rain.test", "absolute"),
    ],
)
def test_invalid_transport_configuration_is_always_rejected(
    field: str, value: str, message: str
) -> None:
    environment = complete_environment()
    environment[field] = value

    with pytest.raises(ValueError, match=message):
        RainLiveConfig.from_mapping(environment, live_mode=False)


def test_live_mode_requires_https() -> None:
    environment = complete_environment()
    environment["RAIN_API_BASE_URL"] = "http://rain.test/v1/issuing"

    with pytest.raises(ValueError, match="HTTPS"):
        RainLiveConfig.from_mapping(environment, live_mode=True)


@pytest.mark.parametrize(
    "missing",
    ["RAIN_API_KEY", "RAIN_USER_ID", "RAIN_COMPANY_ID", "RAIN_WEBHOOK_SECRET"],
)
def test_live_mode_requires_each_credential(missing: str) -> None:
    environment = complete_environment()
    environment[missing] = ""

    with pytest.raises(ValueError, match=missing):
        RainLiveConfig.from_mapping(environment, live_mode=True)


def test_live_mode_requires_one_product_selector() -> None:
    environment = complete_environment()
    environment["RAIN_PRODUCT_ID"] = ""
    environment["RAIN_PRODUCT_REF"] = ""

    with pytest.raises(ValueError, match="PRODUCT_ID or RAIN_PRODUCT_REF"):
        RainLiveConfig.from_mapping(environment, live_mode=True)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("RAIN_WEBHOOK_TOLERANCE_SECONDS", "bad", "integer"),
        ("RAIN_WEBHOOK_TOLERANCE_SECONDS", "0", "positive"),
        ("RAIN_HTTP_TIMEOUT_SECONDS", "bad", "number"),
        ("RAIN_HTTP_TIMEOUT_SECONDS", "-1", "positive"),
    ],
)
def test_numeric_settings_must_be_positive(field: str, value: str, message: str) -> None:
    environment = complete_environment()
    environment[field] = value

    with pytest.raises(ValueError, match=message):
        RainLiveConfig.from_mapping(environment, live_mode=False)
