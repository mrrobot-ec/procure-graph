"""Migration lifecycle: upgrade -> downgrade -> upgrade on a dedicated database."""

from alembic import command
from sqlalchemy import create_engine, inspect, pool, text
from testcontainers.community.postgres import PostgresContainer

from .conftest import alembic_config, migrator_env

EXPECTED_TABLES = {
    "mandates",
    "mission_narrations",
    "procurement_tasks",
    "budget_pools",
    "accounts",
    "journals",
    "journal_lines",
    "providers",
    "provider_offers",
    "evidence_plans",
    "auditions",
    "selection_decisions",
    "payment_proposals",
    "policy_evaluations",
    "approval_decisions",
    "payment_attempts",
    "payment_receipts",
    "provider_response_artifacts",
    "credentials",
    "rail_operations",
    "reconciliation_cases",
    "reconciliation_jobs",
    "outcome_verifications",
    "idempotency_keys",
    "rain_webhook_events",
    "ledger_heads",
    "events",
    "agent_definitions",
    "prompt_versions",
    "spend_grants",
    "grant_reservations",
}


def _inspect_names(url: str) -> tuple[set[str], set[str], set[str]]:
    engine = create_engine(url, poolclass=pool.NullPool)
    try:
        inspector = inspect(engine)
        with engine.connect() as connection:
            functions = set(
                connection.execute(
                    text(
                        "SELECT p.proname FROM pg_proc p"
                        " JOIN pg_namespace n ON n.oid = p.pronamespace"
                        " WHERE n.nspname = 'public'"
                    )
                ).scalars()
            )
        return (
            set(inspector.get_table_names()),
            set(inspector.get_view_names()),
            functions,
        )
    finally:
        engine.dispose()


def test_upgrade_downgrade_upgrade_is_clean(postgres_container: PostgresContainer) -> None:
    url = postgres_container.get_connection_url()
    admin = create_engine(url, isolation_level="AUTOCOMMIT", poolclass=pool.NullPool)
    with admin.connect() as connection:
        connection.execute(text("DROP DATABASE IF EXISTS migration_cycle"))
        connection.execute(text("CREATE DATABASE migration_cycle"))
    admin.dispose()
    cycle_url = url.rsplit("/", 1)[0] + "/migration_cycle"

    with migrator_env(cycle_url):
        command.upgrade(alembic_config(), "head")
        tables, views, functions = _inspect_names(cycle_url)
        assert tables >= EXPECTED_TABLES
        assert "account_balances" in views
        assert functions >= {
            "assert_journal_valid",
            "assert_grant_envelope",
            "assert_budget_pool_invariants",
            "assert_prompt_version_immutable",
            "notify_event",
            "forbid_mutation",
        }

        command.downgrade(alembic_config(), "base")
        tables, views, functions = _inspect_names(cycle_url)
        assert tables <= {"alembic_version"}  # downgrade leaves nothing else behind
        assert "account_balances" not in views
        assert functions.isdisjoint(
            {
                "assert_journal_valid",
                "assert_grant_envelope",
                "assert_budget_pool_invariants",
                "assert_prompt_version_immutable",
                "notify_event",
                "forbid_mutation",
            }
        )
        engine = create_engine(cycle_url, poolclass=pool.NullPool)
        try:
            with engine.connect() as connection:
                assert not connection.execute(
                    text("SELECT has_schema_privilege('migrator', 'public', 'CREATE')")
                ).scalar_one()
        finally:
            engine.dispose()

        command.upgrade(alembic_config(), "head")
        tables, views, functions = _inspect_names(cycle_url)
        assert tables >= EXPECTED_TABLES
        assert "account_balances" in views
        assert "assert_grant_envelope" in functions


def test_migrator_role_owns_schema_objects_and_app_cannot_edit_alembic_version(
    migrated_database: str,
) -> None:
    engine = create_engine(migrated_database, poolclass=pool.NullPool)
    try:
        with engine.connect() as connection:
            assert connection.execute(
                text("SELECT rolcanlogin FROM pg_roles WHERE rolname = 'migrator'")
            ).scalar_one()
            non_migrator_owned = connection.execute(
                text(
                    "SELECT c.relname FROM pg_class c"
                    " JOIN pg_namespace n ON n.oid = c.relnamespace"
                    " JOIN pg_roles r ON r.oid = c.relowner"
                    " WHERE n.nspname = 'public'"
                    " AND c.relkind IN ('r', 'p', 'S', 'v')"
                    " AND r.rolname <> 'migrator'"
                )
            ).scalars()
            assert list(non_migrator_owned) == []
            assert not connection.execute(
                text("SELECT has_table_privilege('app_rw', 'public.alembic_version', 'UPDATE')")
            ).scalar_one()

            table_name = "default_privileges_probe"
            connection.execute(text("SET ROLE migrator"))
            connection.execute(text(f"CREATE TABLE {table_name} (id BIGINT)"))
            connection.execute(text("RESET ROLE"))
            for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                assert connection.execute(
                    text("SELECT has_table_privilege('app_rw', :table, :privilege)"),
                    {"table": f"public.{table_name}", "privilege": privilege},
                ).scalar_one()
            connection.execute(text(f"DROP TABLE {table_name}"))
            connection.commit()
    finally:
        engine.dispose()
