from procuregraph.infrastructure.db.tables import metadata

EXPECTED_TABLES = {
    "accounts",
    "agent_definitions",
    "approval_decisions",
    "auditions",
    "budget_pools",
    "credentials",
    "events",
    "evidence_plans",
    "grant_reservations",
    "idempotency_keys",
    "journal_lines",
    "journals",
    "ledger_heads",
    "mandates",
    "mission_narrations",
    "outcome_verifications",
    "payment_attempts",
    "payment_proposals",
    "payment_receipts",
    "provider_response_artifacts",
    "policy_evaluations",
    "procurement_tasks",
    "prompt_versions",
    "provider_offers",
    "providers",
    "rail_operations",
    "rain_webhook_events",
    "reconciliation_cases",
    "reconciliation_jobs",
    "selection_decisions",
    "spend_grants",
}


def test_core_metadata_matches_migration_0001_table_inventory() -> None:
    assert set(metadata.tables) == EXPECTED_TABLES
