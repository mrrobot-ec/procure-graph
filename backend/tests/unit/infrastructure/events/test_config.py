"""EventStreamConfig: env parsing keeps invalid values on the 500ms default."""

from procuregraph.infrastructure.events.config import (
    DEFAULT_POLL_INTERVAL_MS,
    EVENTS_CHANNEL,
    EventStreamConfig,
    listen_dsn,
)


def test_the_channel_matches_the_notify_trigger() -> None:
    assert EVENTS_CHANNEL == "events"


def test_absent_variable_defaults_to_500ms() -> None:
    config = EventStreamConfig.from_mapping({})
    assert config.poll_interval_ms == DEFAULT_POLL_INTERVAL_MS == 500
    assert config.poll_interval_seconds == 0.5


def test_a_valid_override_is_used() -> None:
    config = EventStreamConfig.from_mapping({"EVENTS_POLL_INTERVAL_MS": "100"})
    assert config.poll_interval_ms == 100
    assert config.poll_interval_seconds == 0.1


def test_a_non_numeric_value_keeps_the_default() -> None:
    assert (
        EventStreamConfig.from_mapping({"EVENTS_POLL_INTERVAL_MS": "fast"}).poll_interval_ms == 500
    )


def test_a_non_positive_value_keeps_the_default() -> None:
    assert EventStreamConfig.from_mapping({"EVENTS_POLL_INTERVAL_MS": "0"}).poll_interval_ms == 500
    assert EventStreamConfig.from_mapping({"EVENTS_POLL_INTERVAL_MS": "-5"}).poll_interval_ms == 500


def test_listen_dsn_strips_the_sqlalchemy_driver_marker() -> None:
    url = "postgresql+psycopg://app_rw:pw@localhost:5432/procuregraph"
    assert listen_dsn(url) == "postgresql://app_rw:pw@localhost:5432/procuregraph"


def test_listen_dsn_leaves_plain_urls_alone() -> None:
    url = "postgresql://app_rw:pw@localhost:5432/procuregraph"
    assert listen_dsn(url) == url
