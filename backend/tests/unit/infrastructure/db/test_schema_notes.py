from procuregraph.infrastructure.db.schema_notes import (
    APP_RW_ROLE,
    APPEND_ONLY_TABLES,
    LEDGER_HASH_BYTES,
    LEDGER_NOTIFY_CHANNEL,
    MIGRATOR_ROLE,
)


def test_schema_constants_match_the_migration_contract() -> None:
    assert APP_RW_ROLE == "app_rw"
    assert MIGRATOR_ROLE == "migrator"
    assert "events" in APPEND_ONLY_TABLES
    assert LEDGER_NOTIFY_CHANNEL == "events"
    assert LEDGER_HASH_BYTES == 32
