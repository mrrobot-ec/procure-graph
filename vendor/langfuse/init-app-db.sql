DO $roles$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'migrator') THEN
        CREATE ROLE migrator LOGIN PASSWORD 'migrator';
    ELSE
        ALTER ROLE migrator WITH LOGIN PASSWORD 'migrator';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_rw') THEN
        CREATE ROLE app_rw LOGIN PASSWORD 'app_rw';
    ELSE
        ALTER ROLE app_rw WITH LOGIN PASSWORD 'app_rw';
    END IF;
END
$roles$;

GRANT CONNECT ON DATABASE procuregraph TO migrator, app_rw;
GRANT USAGE, CREATE ON SCHEMA public TO migrator;

CREATE SCHEMA IF NOT EXISTS langgraph AUTHORIZATION migrator;
ALTER SCHEMA langgraph OWNER TO migrator;
GRANT USAGE ON SCHEMA public, langgraph TO app_rw;

ALTER DEFAULT PRIVILEGES FOR ROLE migrator IN SCHEMA public
    GRANT SELECT, INSERT ON TABLES TO app_rw;
ALTER DEFAULT PRIVILEGES FOR ROLE migrator IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO app_rw;
ALTER DEFAULT PRIVILEGES FOR ROLE migrator IN SCHEMA langgraph
    GRANT SELECT, INSERT ON TABLES TO app_rw;
ALTER DEFAULT PRIVILEGES FOR ROLE migrator IN SCHEMA langgraph
    GRANT USAGE, SELECT ON SEQUENCES TO app_rw;

-- This block is intentionally safe both before and after migrations. The Alembic
-- migration repeats these per-table grants because init scripts run before tables
-- exist on a fresh volume; keeping the catalog here prevents broad future-table DML.
DO $table_privileges$
DECLARE
    table_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'mandates',
        'procurement_tasks',
        'budget_pools',
        'providers',
        'payment_proposals',
        'payment_attempts',
        'credentials',
        'rail_operations',
        'reconciliation_cases',
        'idempotency_keys',
        'rain_webhook_events',
        'ledger_heads',
        'agent_definitions',
        'spend_grants',
        'grant_reservations'
    ] LOOP
        IF to_regclass(format('public.%I', table_name)) IS NOT NULL THEN
            EXECUTE format('GRANT UPDATE ON TABLE public.%I TO app_rw', table_name);
        END IF;
    END LOOP;

    FOREACH table_name IN ARRAY ARRAY[
        'events',
        'journals',
        'journal_lines',
        'policy_evaluations',
        'approval_decisions',
        'prompt_versions'
    ] LOOP
        IF to_regclass(format('public.%I', table_name)) IS NOT NULL THEN
            EXECUTE format(
                'REVOKE UPDATE, DELETE, TRUNCATE ON TABLE public.%I FROM app_rw',
                table_name
            );
        END IF;
    END LOOP;

    -- LangGraph owns mutable checkpoints, but privileges stay limited to its known
    -- tables rather than every future table in the schema.
    FOREACH table_name IN ARRAY ARRAY[
        'checkpoints',
        'checkpoint_blobs',
        'checkpoint_writes'
    ] LOOP
        IF to_regclass(format('langgraph.%I', table_name)) IS NOT NULL THEN
            EXECUTE format(
                'GRANT UPDATE, DELETE ON TABLE langgraph.%I TO app_rw',
                table_name
            );
        END IF;
    END LOOP;
END
$table_privileges$;
