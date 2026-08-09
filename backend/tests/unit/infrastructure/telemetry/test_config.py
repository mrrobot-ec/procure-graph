from procuregraph.infrastructure.telemetry.config import TelemetryConfig


def test_defaults_are_safe_without_langfuse_credentials() -> None:
    config = TelemetryConfig.from_mapping({})

    assert config == TelemetryConfig(
        service_name="procuregraph-api",
        excluded_urls="metrics,healthz",
        langfuse_enabled=False,
    )


def test_explicit_values_enable_langfuse_when_both_keys_exist() -> None:
    config = TelemetryConfig.from_mapping(
        {
            "OTEL_SERVICE_NAME": "mission-api",
            "OTEL_PYTHON_FASTAPI_EXCLUDED_URLS": "healthz,readyz,metrics",
            "LANGFUSE_PUBLIC_KEY": "pk-lf-local",
            "LANGFUSE_SECRET_KEY": "sk-lf-local",
        }
    )

    assert config == TelemetryConfig(
        service_name="mission-api",
        excluded_urls="healthz,readyz,metrics",
        langfuse_enabled=True,
    )


def test_one_langfuse_key_is_not_enough_to_enable_export() -> None:
    config = TelemetryConfig.from_mapping({"LANGFUSE_PUBLIC_KEY": "pk-lf-local"})

    assert config.langfuse_enabled is False
