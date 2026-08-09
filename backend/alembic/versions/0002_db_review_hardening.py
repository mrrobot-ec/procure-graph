"""Close deferred-validation and DB invariant gaps from the Wave-2 review.

Revision ID: 0002
Revises: 0001
Create Date: 2026-08-04
"""

from __future__ import annotations

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: None = None
depends_on: None = None


_JOURNAL_VALIDATION = """
CREATE OR REPLACE FUNCTION assert_journal_valid() RETURNS trigger AS $$
DECLARE
    target_journal_id BIGINT;
    target_mission_id UUID;
    target_reason TEXT;
    target_currency CHAR(3);
    line_count INTEGER;
    debit_total BIGINT;
    credit_total BIGINT;
    bad_lines INTEGER;
    expected_debit TEXT;
    expected_credit TEXT;
    mandate_budget BIGINT;
    alloc_total BIGINT;
    acct RECORD;
BEGIN
    IF TG_TABLE_NAME = 'journals' THEN
        target_journal_id := (to_jsonb(NEW)->>'id')::BIGINT;
    ELSE
        target_journal_id := (to_jsonb(NEW)->>'journal_id')::BIGINT;
    END IF;
    SELECT mission_id, reason, currency
      INTO target_mission_id, target_reason, target_currency
      FROM journals WHERE id = target_journal_id;

    SELECT COUNT(*),
           COALESCE(SUM(amount_minor) FILTER (WHERE direction = 'debit'), 0),
           COALESCE(SUM(amount_minor) FILTER (WHERE direction = 'credit'), 0)
      INTO line_count, debit_total, credit_total
      FROM journal_lines WHERE journal_id = target_journal_id;
    IF line_count < 2 THEN
        RAISE EXCEPTION 'journal % invalid: fewer than 2 lines', target_journal_id
            USING ERRCODE = '23514';
    END IF;
    IF debit_total <> credit_total THEN
        RAISE EXCEPTION 'journal % invalid: unbalanced (debits %, credits %)',
            target_journal_id, debit_total, credit_total USING ERRCODE = '23514';
    END IF;

    SELECT COUNT(*) INTO bad_lines
      FROM journal_lines jl JOIN accounts a ON a.id = jl.account_id
     WHERE jl.journal_id = target_journal_id
       AND (a.mission_id <> target_mission_id OR a.currency <> target_currency);
    IF bad_lines > 0 THEN
        RAISE EXCEPTION
            'journal % invalid: line account outside journal mission/currency',
            target_journal_id USING ERRCODE = '23514';
    END IF;

    CASE target_reason
        WHEN 'allocate' THEN expected_debit := 'funding';   expected_credit := 'available';
        WHEN 'reserve'  THEN expected_debit := 'available'; expected_credit := 'reserved';
        WHEN 'commit'   THEN expected_debit := 'reserved';  expected_credit := 'spent';
        WHEN 'release'  THEN expected_debit := 'reserved';  expected_credit := 'available';
        WHEN 'refund'   THEN expected_debit := 'spent';     expected_credit := 'available';
        WHEN 'transfer' THEN expected_debit := 'available'; expected_credit := 'available';
    END CASE;
    SELECT COUNT(*) INTO bad_lines
      FROM journal_lines jl JOIN accounts a ON a.id = jl.account_id
     WHERE jl.journal_id = target_journal_id
       AND ((jl.direction = 'debit'  AND a.kind <> expected_debit)
         OR (jl.direction = 'credit' AND a.kind <> expected_credit));
    IF bad_lines > 0 THEN
        RAISE EXCEPTION
            'journal % invalid: posting pair violates matrix for reason %',
            target_journal_id, target_reason USING ERRCODE = '23514';
    END IF;

    IF target_reason = 'transfer' AND EXISTS (
        SELECT 1
          FROM journal_lines debit_line
          JOIN accounts debit_account ON debit_account.id = debit_line.account_id
          JOIN journal_lines credit_line
            ON credit_line.journal_id = debit_line.journal_id
           AND credit_line.direction = 'credit'
          JOIN accounts credit_account ON credit_account.id = credit_line.account_id
         WHERE debit_line.journal_id = target_journal_id
           AND debit_line.direction = 'debit'
           AND debit_account.pool_id = credit_account.pool_id
    ) THEN
        RAISE EXCEPTION
            'journal % invalid: transfer requires distinct source and target pools',
            target_journal_id USING ERRCODE = '23514';
    END IF;

    SELECT budget_minor INTO mandate_budget
      FROM mandates WHERE id = target_mission_id;

    -- Allocation-specific rule precedes the equivalent funding bound so the
    -- invariant-matrix row has its own stable diagnostic.
    IF target_reason = 'allocate' THEN
        SELECT COALESCE(SUM(jl.amount_minor), 0) INTO alloc_total
          FROM journals j
          JOIN journal_lines jl ON jl.journal_id = j.id
          JOIN accounts a ON a.id = jl.account_id
         WHERE j.mission_id = target_mission_id
           AND j.reason = 'allocate'
           AND jl.direction = 'debit'
           AND a.kind = 'funding';
        IF alloc_total > mandate_budget THEN
            RAISE EXCEPTION
                'journal % invalid: allocations % exceed mandate budget %',
                target_journal_id, alloc_total, mandate_budget USING ERRCODE = '23514';
        END IF;
    END IF;

    FOR acct IN
        SELECT a.id, a.kind,
               COALESCE(SUM(CASE jl.direction WHEN 'credit' THEN jl.amount_minor
                                              ELSE -jl.amount_minor END), 0) AS balance
          FROM accounts a JOIN journal_lines jl ON jl.account_id = a.id
         WHERE a.id IN (
             SELECT account_id FROM journal_lines WHERE journal_id = target_journal_id
         )
         GROUP BY a.id, a.kind
    LOOP
        IF acct.kind <> 'funding' AND acct.balance < 0 THEN
            RAISE EXCEPTION
                'journal % invalid: % account % balance % below zero',
                target_journal_id, acct.kind, acct.id, acct.balance
                USING ERRCODE = '23514';
        END IF;
        IF acct.kind = 'funding'
           AND (acct.balance > 0 OR acct.balance < -mandate_budget) THEN
            RAISE EXCEPTION
                'journal % invalid: funding balance % outside [-%, 0]',
                target_journal_id, acct.balance, mandate_budget USING ERRCODE = '23514';
        END IF;
    END LOOP;

    RETURN NULL;
END $$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER journal_lines_valid
  AFTER INSERT ON journal_lines DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION assert_journal_valid();
"""


_GRANT_ENVELOPE = """
CREATE OR REPLACE FUNCTION assert_grant_envelope() RETURNS trigger AS $$
DECLARE
    target_grant_id UUID;
    maximum BIGINT;
    consumed BIGINT;
BEGIN
    IF TG_TABLE_NAME = 'spend_grants' THEN
        target_grant_id := (to_jsonb(NEW)->>'id')::UUID;
    ELSE
        target_grant_id := (to_jsonb(NEW)->>'grant_id')::UUID;
    END IF;
    SELECT max_total_minor INTO maximum
      FROM spend_grants WHERE id = target_grant_id FOR UPDATE;
    IF maximum IS NULL THEN
        RETURN NULL;
    END IF;
    SELECT COALESCE(SUM(amount_minor), 0) INTO consumed
      FROM grant_reservations
     WHERE grant_id = target_grant_id AND status IN ('reserved', 'committed');
    IF consumed > maximum THEN
        RAISE EXCEPTION
            'grant envelope exceeded for grant %: reserved+committed % > max_total_minor %',
            target_grant_id, consumed, maximum USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END $$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER grant_reservations_envelope_valid
  AFTER INSERT OR UPDATE ON grant_reservations DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION assert_grant_envelope();
CREATE CONSTRAINT TRIGGER spend_grants_envelope_valid
  AFTER UPDATE ON spend_grants DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION assert_grant_envelope();
"""


_BUDGET_POOL_INVARIANTS = """
CREATE OR REPLACE FUNCTION assert_budget_pool_invariants() RETURNS trigger AS $$
DECLARE
    target_mission_id UUID;
    mandate_budget BIGINT;
    declared_total BIGINT;
    has_cycle BOOLEAN;
    maximum_depth INTEGER;
BEGIN
    target_mission_id := (to_jsonb(NEW)->>'mission_id')::UUID;
    SELECT budget_minor INTO mandate_budget
      FROM mandates WHERE id = target_mission_id FOR UPDATE;
    SELECT COALESCE(SUM(allocated_minor), 0) INTO declared_total
      FROM budget_pools WHERE mission_id = target_mission_id;
    IF declared_total > mandate_budget THEN
        RAISE EXCEPTION
            'declared pool allocations % exceed mandate budget % for mission %',
            declared_total, mandate_budget, target_mission_id USING ERRCODE = '23514';
    END IF;

    WITH RECURSIVE ancestry AS (
        SELECT id, parent_id, ARRAY[id] AS path, 1 AS depth, FALSE AS cycle
          FROM budget_pools WHERE mission_id = target_mission_id
        UNION ALL
        SELECT ancestry.id, parent.parent_id, ancestry.path || parent.id,
               ancestry.depth + 1, parent.id = ANY(ancestry.path)
          FROM ancestry
          JOIN budget_pools parent ON parent.id = ancestry.parent_id
         WHERE NOT ancestry.cycle AND ancestry.depth <= 4
    )
    SELECT COALESCE(BOOL_OR(cycle), FALSE), COALESCE(MAX(depth), 0)
      INTO has_cycle, maximum_depth FROM ancestry;
    IF has_cycle THEN
        RAISE EXCEPTION 'budget pool hierarchy contains a cycle for mission %',
            target_mission_id USING ERRCODE = '23514';
    END IF;
    IF maximum_depth > 3 THEN
        RAISE EXCEPTION 'budget pool hierarchy depth exceeds 3 for mission %',
            target_mission_id USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END $$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER budget_pool_invariants_valid
  AFTER INSERT OR UPDATE ON budget_pools DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION assert_budget_pool_invariants();
"""


_ROLE_AND_PRIVILEGES = """
-- Role creation and attributes (LOGIN included) are owned by
-- alembic/bootstrap_roles.sql, run by the cluster administrator BEFORE
-- Alembic (design/02 §8): migrations own grants only. `ALTER ROLE ... LOGIN`
-- requires CREATEROLE, which the migrator role deliberately lacks.

DO $$
DECLARE obj RECORD;
BEGIN
    FOR obj IN
        SELECT c.relkind, n.nspname, c.relname
          FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v')
           AND NOT EXISTS (
               SELECT 1 FROM pg_depend d
                WHERE d.classid = 'pg_class'::regclass
                  AND d.objid = c.oid AND d.deptype = 'e'
           )
    LOOP
        EXECUTE format(
            'ALTER %s %I.%I OWNER TO migrator',
            CASE obj.relkind
                WHEN 'v' THEN 'VIEW'
                ELSE 'TABLE'
            END,
            obj.nspname,
            obj.relname
        );
    END LOOP;
    FOR obj IN
        SELECT p.oid::regprocedure AS signature
          FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
         WHERE n.nspname = 'public'
           AND NOT EXISTS (
               SELECT 1 FROM pg_depend d
                WHERE d.classid = 'pg_proc'::regclass
                  AND d.objid = p.oid AND d.deptype = 'e'
           )
    LOOP
        EXECUTE format('ALTER FUNCTION %s OWNER TO migrator', obj.signature);
    END LOOP;
END $$;

REVOKE ALL PRIVILEGES ON TABLE alembic_version FROM app_rw;
ALTER DEFAULT PRIVILEGES FOR ROLE migrator IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_rw;
ALTER DEFAULT PRIVILEGES FOR ROLE migrator IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO app_rw;
"""


# The 0001 definition is restored when downgrading this additive revision.
_RESTORE_0001_JOURNAL_VALIDATION = """
CREATE OR REPLACE FUNCTION assert_journal_valid() RETURNS trigger AS $$
DECLARE
    line_count INTEGER; debit_total BIGINT; credit_total BIGINT; bad_lines INTEGER;
    expected_debit TEXT; expected_credit TEXT; mandate_budget BIGINT;
    alloc_total BIGINT; acct RECORD;
BEGIN
    SELECT COUNT(*),
           COALESCE(SUM(amount_minor) FILTER (WHERE direction = 'debit'), 0),
           COALESCE(SUM(amount_minor) FILTER (WHERE direction = 'credit'), 0)
      INTO line_count, debit_total, credit_total
      FROM journal_lines WHERE journal_id = NEW.id;
    IF line_count < 2 THEN
        RAISE EXCEPTION 'journal % invalid: fewer than 2 lines', NEW.id
            USING ERRCODE = '23514';
    END IF;
    IF debit_total <> credit_total THEN
        RAISE EXCEPTION 'journal % invalid: unbalanced (debits %, credits %)',
            NEW.id, debit_total, credit_total USING ERRCODE = '23514';
    END IF;
    SELECT COUNT(*) INTO bad_lines
      FROM journal_lines jl JOIN accounts a ON a.id = jl.account_id
     WHERE jl.journal_id = NEW.id
       AND (a.mission_id <> NEW.mission_id OR a.currency <> NEW.currency);
    IF bad_lines > 0 THEN
        RAISE EXCEPTION
            'journal % invalid: line account outside journal mission/currency', NEW.id
            USING ERRCODE = '23514';
    END IF;
    CASE NEW.reason
        WHEN 'allocate' THEN expected_debit := 'funding'; expected_credit := 'available';
        WHEN 'reserve' THEN expected_debit := 'available'; expected_credit := 'reserved';
        WHEN 'commit' THEN expected_debit := 'reserved'; expected_credit := 'spent';
        WHEN 'release' THEN expected_debit := 'reserved'; expected_credit := 'available';
        WHEN 'refund' THEN expected_debit := 'spent'; expected_credit := 'available';
        WHEN 'transfer' THEN expected_debit := 'available'; expected_credit := 'available';
    END CASE;
    SELECT COUNT(*) INTO bad_lines
      FROM journal_lines jl JOIN accounts a ON a.id = jl.account_id
     WHERE jl.journal_id = NEW.id
       AND ((jl.direction = 'debit' AND a.kind <> expected_debit)
         OR (jl.direction = 'credit' AND a.kind <> expected_credit));
    IF bad_lines > 0 THEN
        RAISE EXCEPTION 'journal % invalid: posting pair violates matrix for reason %',
            NEW.id, NEW.reason USING ERRCODE = '23514';
    END IF;
    SELECT budget_minor INTO mandate_budget FROM mandates WHERE id = NEW.mission_id;
    FOR acct IN
        SELECT a.id, a.kind,
               COALESCE(SUM(CASE jl.direction WHEN 'credit' THEN jl.amount_minor
                                              ELSE -jl.amount_minor END), 0) AS balance
          FROM accounts a JOIN journal_lines jl ON jl.account_id = a.id
         WHERE a.id IN (SELECT account_id FROM journal_lines WHERE journal_id = NEW.id)
         GROUP BY a.id, a.kind
    LOOP
        IF acct.kind <> 'funding' AND acct.balance < 0 THEN
            RAISE EXCEPTION 'journal % invalid: % account % balance % below zero',
                NEW.id, acct.kind, acct.id, acct.balance USING ERRCODE = '23514';
        END IF;
        IF acct.kind = 'funding'
           AND (acct.balance > 0 OR acct.balance < -mandate_budget) THEN
            RAISE EXCEPTION 'journal % invalid: funding balance % outside [-%, 0]',
                NEW.id, acct.balance, mandate_budget USING ERRCODE = '23514';
        END IF;
    END LOOP;
    IF NEW.reason = 'allocate' THEN
        SELECT COALESCE(SUM(jl.amount_minor), 0) INTO alloc_total
          FROM journals j JOIN journal_lines jl ON jl.journal_id = j.id
          JOIN accounts a ON a.id = jl.account_id
         WHERE j.mission_id = NEW.mission_id AND j.reason = 'allocate'
           AND jl.direction = 'debit' AND a.kind = 'funding';
        IF alloc_total > mandate_budget THEN
            RAISE EXCEPTION 'journal % invalid: allocations % exceed mandate budget %',
                NEW.id, alloc_total, mandate_budget USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NULL;
END $$ LANGUAGE plpgsql;
"""


def upgrade() -> None:
    op.execute(_JOURNAL_VALIDATION)
    op.execute(_GRANT_ENVELOPE)
    op.execute(_BUDGET_POOL_INVARIANTS)
    op.execute(_ROLE_AND_PRIVILEGES)


def downgrade() -> None:
    op.execute("DROP TRIGGER budget_pool_invariants_valid ON budget_pools")
    op.execute("DROP FUNCTION assert_budget_pool_invariants()")
    op.execute("DROP TRIGGER spend_grants_envelope_valid ON spend_grants")
    op.execute("DROP TRIGGER grant_reservations_envelope_valid ON grant_reservations")
    op.execute("DROP FUNCTION assert_grant_envelope()")
    op.execute("DROP TRIGGER journal_lines_valid ON journal_lines")
    op.execute(_RESTORE_0001_JOURNAL_VALIDATION)
    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE migrator IN SCHEMA public "
        "REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM app_rw"
    )
    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE migrator IN SCHEMA public "
        "REVOKE USAGE, SELECT ON SEQUENCES FROM app_rw"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE alembic_version TO app_rw")
    # 0001 left this database-local schema grant behind when downgrading to
    # base. Revoking here makes the full head -> base cycle clean; 0001 grants
    # it again before any subsequent upgrade.
    op.execute("REVOKE USAGE, CREATE ON SCHEMA public FROM migrator")
