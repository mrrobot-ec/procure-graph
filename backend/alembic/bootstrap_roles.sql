-- Run once as the cluster administrator before Alembic.
-- Authentication (password, IAM, or client certificate) is environment-owned;
-- this bootstrap only establishes role capabilities and schema ownership policy.
DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app_rw') THEN
        CREATE ROLE app_rw NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'migrator') THEN
        CREATE ROLE migrator LOGIN;
    ELSE
        ALTER ROLE migrator LOGIN;
    END IF;
END $$;

GRANT USAGE, CREATE ON SCHEMA public TO migrator;

