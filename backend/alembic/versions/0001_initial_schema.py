"""Initial schema — design/02-database.md rev 4 §3 DDL verbatim.

Includes the §7 adopted deltas: rail_operations gains status 'prepared' plus the
encrypted-at-rest prepared_payload column, and approval_decisions gains the
partial unique "one terminal decision per (proposal, proposal_version)".
Roles app_rw/migrator with immutability REVOKEs (incl. TRUNCATE) per §0/§8.

Revision ID: 0001
Revises:
Create Date: 2026-08-04
"""

from __future__ import annotations

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: None = None
depends_on: None = None

_ROLES = """
DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app_rw') THEN
        CREATE ROLE app_rw NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'migrator') THEN
        CREATE ROLE migrator NOLOGIN;
    END IF;
END $$;
"""

_MISSION_CORE = """
CREATE TABLE mandates (
    id              UUID PRIMARY KEY,                -- = mission_id everywhere
    status          TEXT NOT NULL CHECK (status IN
                     ('draft','active','completed','frozen','failed')),
    raw_prompt      TEXT NOT NULL,
    compiled        JSONB,
    quality_target_bp INTEGER CHECK (quality_target_bp BETWEEN 0 AND 10000),
    deadline_seconds  INTEGER CHECK (deadline_seconds > 0),
    budget_minor    BIGINT NOT NULL CHECK (budget_minor > 0),  -- IMMUTABLE ceiling
    currency        CHAR(3) NOT NULL DEFAULT 'USD' CHECK (currency = 'USD'),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE procurement_tasks (
    id              UUID PRIMARY KEY,
    mission_id      UUID NOT NULL REFERENCES mandates(id),
    kind            TEXT NOT NULL CHECK (kind IN ('audition','purchase','verification')),
    provider_id     TEXT,                            -- FK added below
    status          TEXT NOT NULL CHECK (status IN ('pending','running','done','failed')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, mission_id)
);
CREATE UNIQUE INDEX one_purchase_task_per_mission
  ON procurement_tasks (mission_id) WHERE kind = 'purchase';
CREATE UNIQUE INDEX one_audition_task_per_provider
  ON procurement_tasks (mission_id, provider_id) WHERE kind = 'audition';
"""

_POOLS_ACCOUNTS = """
CREATE TABLE budget_pools (
    id              UUID PRIMARY KEY,
    mission_id      UUID NOT NULL REFERENCES mandates(id),
    pool_key        TEXT NOT NULL,                   -- 'benchmark'|'purchase'|'contingency' seeds
    kind            TEXT NOT NULL CHECK (kind IN ('benchmark','purchase','contingency')),
    parent_id       UUID,
    allocated_minor BIGINT NOT NULL CHECK (allocated_minor >= 0), -- declared ceiling
    currency        CHAR(3) NOT NULL DEFAULT 'USD' CHECK (currency = 'USD'),
    UNIQUE (mission_id, pool_key),                   -- nesting-safe (NOT unique on kind)
    UNIQUE (id, mission_id),
    FOREIGN KEY (parent_id, mission_id) REFERENCES budget_pools (id, mission_id)
);

CREATE TABLE accounts (
    id              UUID PRIMARY KEY,
    mission_id      UUID NOT NULL REFERENCES mandates(id),
    pool_id         UUID,
    kind            TEXT NOT NULL CHECK (kind IN ('funding','available','reserved','spent')),
    currency        CHAR(3) NOT NULL DEFAULT 'USD' CHECK (currency = 'USD'),
    CHECK ((kind = 'funding') = (pool_id IS NULL)),  -- funding <=> no pool
    UNIQUE (id, mission_id),
    FOREIGN KEY (pool_id, mission_id) REFERENCES budget_pools (id, mission_id)
);
CREATE UNIQUE INDEX one_funding_account_per_mission
  ON accounts (mission_id) WHERE kind = 'funding';
CREATE UNIQUE INDEX one_account_per_pool_kind
  ON accounts (pool_id, kind) WHERE pool_id IS NOT NULL;
"""

_JOURNAL = """
CREATE TABLE journals (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    mission_id      UUID NOT NULL REFERENCES mandates(id),
    reason          TEXT NOT NULL CHECK (reason IN
                     ('allocate','reserve','commit','release','refund','transfer')),
    proposal_id     UUID,                            -- FK added after proposals
    idempotency_key TEXT NOT NULL UNIQUE,
    currency        CHAR(3) NOT NULL DEFAULT 'USD' CHECK (currency = 'USD'),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ( (reason IN ('reserve','commit','release','refund')) = (proposal_id IS NOT NULL) )
);

CREATE TABLE journal_lines (
    journal_id      BIGINT NOT NULL REFERENCES journals(id),
    line_no         SMALLINT NOT NULL,
    account_id      UUID NOT NULL REFERENCES accounts(id),
    direction       TEXT NOT NULL CHECK (direction IN ('debit','credit')),
    amount_minor    BIGINT NOT NULL CHECK (amount_minor > 0),
    PRIMARY KEY (journal_id, line_no)
);

-- Immutability: journals + lines are append-only (corrections = reversal journals).
CREATE OR REPLACE FUNCTION forbid_mutation() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION '% is append-only', TG_TABLE_NAME; END $$ LANGUAGE plpgsql;
CREATE TRIGGER journals_append_only BEFORE UPDATE OR DELETE ON journals
  FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
CREATE TRIGGER journal_lines_append_only BEFORE UPDATE OR DELETE ON journal_lines
  FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
"""

# Deferred journal validation at COMMIT (fires per journal row -> catches empty
# journals). Rules 1-7 per design/02 §3, posting matrix per §5.
_ASSERT_JOURNAL_VALID = """
CREATE OR REPLACE FUNCTION assert_journal_valid() RETURNS trigger AS $$
DECLARE
    line_count      INTEGER;
    debit_total     BIGINT;
    credit_total    BIGINT;
    bad_lines       INTEGER;
    expected_debit  TEXT;
    expected_credit TEXT;
    mandate_budget  BIGINT;
    alloc_total     BIGINT;
    acct            RECORD;
BEGIN
    -- rule 1: a journal has at least two lines
    SELECT COUNT(*),
           COALESCE(SUM(amount_minor) FILTER (WHERE direction = 'debit'), 0),
           COALESCE(SUM(amount_minor) FILTER (WHERE direction = 'credit'), 0)
      INTO line_count, debit_total, credit_total
      FROM journal_lines
     WHERE journal_id = NEW.id;
    IF line_count < 2 THEN
        RAISE EXCEPTION 'journal % invalid: fewer than 2 lines', NEW.id
            USING ERRCODE = '23514';
    END IF;

    -- rule 2: sum(debits) = sum(credits)
    IF debit_total <> credit_total THEN
        RAISE EXCEPTION 'journal % invalid: unbalanced (debits %, credits %)',
            NEW.id, debit_total, credit_total USING ERRCODE = '23514';
    END IF;

    -- rule 3: every line's account belongs to the journal's mission + currency
    SELECT COUNT(*) INTO bad_lines
      FROM journal_lines jl
      JOIN accounts a ON a.id = jl.account_id
     WHERE jl.journal_id = NEW.id
       AND (a.mission_id <> NEW.mission_id OR a.currency <> NEW.currency);
    IF bad_lines > 0 THEN
        RAISE EXCEPTION
            'journal % invalid: line account outside journal mission/currency', NEW.id
            USING ERRCODE = '23514';
    END IF;

    -- rule 4: posting matrix by reason (§5) — exact (debit-kind, credit-kind) pairs only
    CASE NEW.reason
        WHEN 'allocate' THEN expected_debit := 'funding';   expected_credit := 'available';
        WHEN 'reserve'  THEN expected_debit := 'available'; expected_credit := 'reserved';
        WHEN 'commit'   THEN expected_debit := 'reserved';  expected_credit := 'spent';
        WHEN 'release'  THEN expected_debit := 'reserved';  expected_credit := 'available';
        WHEN 'refund'   THEN expected_debit := 'spent';     expected_credit := 'available';
        WHEN 'transfer' THEN expected_debit := 'available'; expected_credit := 'available';
    END CASE;
    SELECT COUNT(*) INTO bad_lines
      FROM journal_lines jl
      JOIN accounts a ON a.id = jl.account_id
     WHERE jl.journal_id = NEW.id
       AND ((jl.direction = 'debit'  AND a.kind <> expected_debit)
         OR (jl.direction = 'credit' AND a.kind <> expected_credit));
    IF bad_lines > 0 THEN
        RAISE EXCEPTION
            'journal % invalid: posting pair violates matrix for reason %',
            NEW.id, NEW.reason USING ERRCODE = '23514';
    END IF;

    -- rules 5 + 6: balances of every account touched by this journal
    SELECT budget_minor INTO mandate_budget FROM mandates WHERE id = NEW.mission_id;
    FOR acct IN
        SELECT a.id, a.kind,
               COALESCE(SUM(CASE jl.direction WHEN 'credit' THEN jl.amount_minor
                                              ELSE -jl.amount_minor END), 0) AS balance
          FROM accounts a
          JOIN journal_lines jl ON jl.account_id = a.id
         WHERE a.id IN (SELECT account_id FROM journal_lines WHERE journal_id = NEW.id)
         GROUP BY a.id, a.kind
    LOOP
        IF acct.kind <> 'funding' AND acct.balance < 0 THEN
            RAISE EXCEPTION
                'journal % invalid: % account % balance % below zero',
                NEW.id, acct.kind, acct.id, acct.balance USING ERRCODE = '23514';
        END IF;
        IF acct.kind = 'funding'
           AND (acct.balance > 0 OR acct.balance < -mandate_budget) THEN
            RAISE EXCEPTION
                'journal % invalid: funding balance % outside [-%, 0]',
                NEW.id, acct.balance, mandate_budget USING ERRCODE = '23514';
        END IF;
    END LOOP;

    -- rule 7: for allocate, total journalized allocations <= mandate budget
    IF NEW.reason = 'allocate' THEN
        SELECT COALESCE(SUM(jl.amount_minor), 0) INTO alloc_total
          FROM journals j
          JOIN journal_lines jl ON jl.journal_id = j.id
          JOIN accounts a ON a.id = jl.account_id
         WHERE j.mission_id = NEW.mission_id
           AND j.reason = 'allocate'
           AND jl.direction = 'debit'
           AND a.kind = 'funding';
        IF alloc_total > mandate_budget THEN
            RAISE EXCEPTION
                'journal % invalid: allocations % exceed mandate budget %',
                NEW.id, alloc_total, mandate_budget USING ERRCODE = '23514';
        END IF;
    END IF;

    RETURN NULL;
END $$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER journal_valid
  AFTER INSERT ON journals DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION assert_journal_valid();

CREATE VIEW account_balances AS
  SELECT a.id AS account_id, a.mission_id, a.pool_id, a.kind,
         COALESCE(SUM(CASE jl.direction WHEN 'credit' THEN jl.amount_minor
                                        ELSE -jl.amount_minor END), 0) AS balance_minor
  FROM accounts a LEFT JOIN journal_lines jl ON jl.account_id = a.id
  GROUP BY a.id;
"""

_PROVIDERS_EVIDENCE = """
CREATE TABLE providers (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    rail            TEXT NOT NULL CHECK (rail IN ('x402','rain_card')),
    category        TEXT NOT NULL,
    endpoint_url    TEXT NOT NULL,
    trial_endpoint_url TEXT
);
ALTER TABLE procurement_tasks
  ADD CONSTRAINT tasks_provider_fk FOREIGN KEY (provider_id) REFERENCES providers(id);

CREATE TABLE provider_offers (               -- price lives HERE, never on providers
    id              UUID PRIMARY KEY,
    mission_id      UUID NOT NULL REFERENCES mandates(id),
    provider_id     TEXT NOT NULL REFERENCES providers(id),
    price_minor     BIGINT NOT NULL CHECK (price_minor >= 0),
    currency        CHAR(3) NOT NULL DEFAULT 'USD' CHECK (currency = 'USD'),
    pricing_model   TEXT NOT NULL CHECK (pricing_model IN ('per_unit','flat_bundle')),
    claimed_quality_bp INTEGER CHECK (claimed_quality_bp BETWEEN 0 AND 10000),
    merchant_id     TEXT NOT NULL,
    merchant_name   TEXT NOT NULL,
    terms           JSONB NOT NULL DEFAULT '{}',
    version         INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
    expires_at      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (mission_id, provider_id, version),
    UNIQUE (id, mission_id)
);

CREATE TABLE evidence_plans (
    id              UUID PRIMARY KEY,
    mission_id      UUID NOT NULL UNIQUE REFERENCES mandates(id),
    decision        TEXT NOT NULL CHECK (decision IN ('run_audition','reuse','skip')),
    rationale       JSONB NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE auditions (                     -- was "benchmarks"; product vocabulary
    id              UUID PRIMARY KEY,
    mission_id      UUID NOT NULL REFERENCES mandates(id),
    task_id         UUID NOT NULL,
    provider_id     TEXT NOT NULL REFERENCES providers(id),
    offer_id        UUID,
    attempt_id      UUID,
    evidence_class  TEXT NOT NULL CHECK (evidence_class IN
                     ('measured_production','measured_trial','provider_claim')),
    quality_bp      INTEGER NOT NULL CHECK (quality_bp BETWEEN 0 AND 10000),
    latency_ms      INTEGER NOT NULL CHECK (latency_ms >= 0),
    cost_minor      BIGINT NOT NULL CHECK (cost_minor >= 0),
    raw_samples     JSONB NOT NULL DEFAULT '[]',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (task_id, mission_id) REFERENCES procurement_tasks (id, mission_id),
    FOREIGN KEY (offer_id, mission_id) REFERENCES provider_offers (id, mission_id)
);

CREATE TABLE selection_decisions (
    id              UUID PRIMARY KEY,
    mission_id      UUID NOT NULL UNIQUE REFERENCES mandates(id),
    offer_id        UUID NOT NULL,
    scoring_policy_version TEXT NOT NULL,
    scoring_policy_hash    TEXT NOT NULL,
    term_breakdown  JSONB NOT NULL,
    decided_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (offer_id, mission_id) REFERENCES provider_offers (id, mission_id)
);
"""

_PROPOSALS_POLICY = """
CREATE TABLE payment_proposals (
    id              UUID PRIMARY KEY,
    mission_id      UUID NOT NULL REFERENCES mandates(id),
    pool_id         UUID NOT NULL,
    task_id         UUID NOT NULL,
    provider_id     TEXT NOT NULL REFERENCES providers(id),
    offer_id        UUID,                    -- NULL for audition micro-payments
    rail            TEXT NOT NULL CHECK (rail IN ('x402','rain_card')),
    amount_minor    BIGINT NOT NULL CHECK (amount_minor > 0),
    currency        CHAR(3) NOT NULL DEFAULT 'USD' CHECK (currency = 'USD'),
    state           TEXT NOT NULL CHECK (state IN
                     ('proposed','policy_allowed','policy_blocked','policy_escalated',
                      'reserved','executing','settled','failed','compensated')),
    version         INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
    current_policy_evaluation_id UUID,       -- FK added below
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, mission_id),
    FOREIGN KEY (pool_id, mission_id) REFERENCES budget_pools (id, mission_id),
    FOREIGN KEY (task_id, mission_id) REFERENCES procurement_tasks (id, mission_id),
    FOREIGN KEY (offer_id, mission_id) REFERENCES provider_offers (id, mission_id)
);
ALTER TABLE journals ADD CONSTRAINT journals_proposal_fk
  FOREIGN KEY (proposal_id, mission_id) REFERENCES payment_proposals (id, mission_id);

CREATE TABLE policy_evaluations (            -- APPEND-ONLY: full verdict history
    id              UUID PRIMARY KEY,
    proposal_id     UUID NOT NULL REFERENCES payment_proposals(id),
    proposal_version INTEGER NOT NULL CHECK (proposal_version > 0),
    policy_version  TEXT NOT NULL,
    policy_hash     TEXT NOT NULL,
    input_digest    TEXT NOT NULL,
    verdict         TEXT NOT NULL CHECK (verdict IN ('allow','block','escalate')),
    block_class     TEXT CHECK (block_class IN ('security','validation')),
    rule_results    JSONB NOT NULL,
    approval_decision_id UUID,               -- FK added below
    evaluated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ((verdict = 'block') = (block_class IS NOT NULL))
);
CREATE TRIGGER policy_evaluations_append_only BEFORE UPDATE OR DELETE
  ON policy_evaluations FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
ALTER TABLE payment_proposals ADD CONSTRAINT current_evaluation_fk
  FOREIGN KEY (current_policy_evaluation_id) REFERENCES policy_evaluations(id);

CREATE TABLE approval_decisions (            -- APPEND-ONLY: escalation approvals
    id              UUID PRIMARY KEY,
    proposal_id     UUID NOT NULL REFERENCES payment_proposals(id),
    proposal_version INTEGER NOT NULL CHECK (proposal_version > 0),
    approver        TEXT NOT NULL,           -- real identity = ADR-004 roadmap
    decision        TEXT NOT NULL CHECK (decision IN ('approved','rejected')),
    merchant_amount_digest TEXT NOT NULL,
    decided_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TRIGGER approval_decisions_append_only BEFORE UPDATE OR DELETE
  ON approval_decisions FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
ALTER TABLE policy_evaluations ADD CONSTRAINT approval_fk
  FOREIGN KEY (approval_decision_id) REFERENCES approval_decisions(id);

-- §7 race-closer: one terminal decision per (proposal, proposal_version);
-- first valid decision wins.
CREATE UNIQUE INDEX one_terminal_approval_per_proposal_version
  ON approval_decisions (proposal_id, proposal_version)
  WHERE decision IN ('approved','rejected');
"""

_ATTEMPTS_RAIL = """
CREATE TABLE payment_attempts (
    id              UUID PRIMARY KEY,
    proposal_id     UUID NOT NULL,
    mission_id      UUID NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    status          TEXT NOT NULL CHECK (status IN
                     ('pending','submitted','reconciling','settlement_unknown',
                      'confirmed','failed')),
    rail_ref        TEXT,                    -- monad tx hash / card auth id
    rail_amount     NUMERIC(38,0),
    rail_currency   TEXT,
    request_digest  TEXT NOT NULL,
    response_redacted JSONB,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, mission_id),
    FOREIGN KEY (proposal_id, mission_id) REFERENCES payment_proposals (id, mission_id)
);
CREATE UNIQUE INDEX one_live_attempt_per_proposal
  ON payment_attempts (proposal_id) WHERE status <> 'failed';
ALTER TABLE auditions ADD CONSTRAINT auditions_attempt_fk
  FOREIGN KEY (attempt_id, mission_id) REFERENCES payment_attempts (id, mission_id);

CREATE TABLE payment_receipts (
    id              UUID PRIMARY KEY,
    attempt_id      UUID NOT NULL UNIQUE REFERENCES payment_attempts(id),
    kind            TEXT NOT NULL CHECK (kind IN
                     ('x402_settlement','card_transaction','signed_receipt')),
    external_ref    TEXT NOT NULL,           -- tx hash / auth id / receipt id
    payload_redacted JSONB NOT NULL,
    received_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE credentials (                   -- was "cards"; internal vocabulary
    id              UUID PRIMARY KEY,
    proposal_id     UUID NOT NULL UNIQUE REFERENCES payment_proposals(id),
                                             -- FULL unique: replacement unsupported
    merchant_lock   TEXT NOT NULL,
    limit_minor     BIGINT NOT NULL CHECK (limit_minor > 0),
    expires_at      TIMESTAMPTZ NOT NULL,
    state           TEXT NOT NULL CHECK (state IN
                     ('active','locked','used','retired','expired'))
);

-- §7 adds status 'prepared' + prepared_payload (exact signed bytes + nonce,
-- encrypted by the application before persistence, reused verbatim on retry).
CREATE TABLE rail_operations (               -- typed external side-effect log
    id              UUID PRIMARY KEY,
    rail            TEXT NOT NULL CHECK (rail IN ('rain','x402')),
    operation_type  TEXT NOT NULL CHECK (operation_type IN
                     ('issue_card','freeze_card','retire_card',
                      'submit_payment','confirm_settlement')),
    proposal_id     UUID NOT NULL REFERENCES payment_proposals(id),
    attempt_id      UUID REFERENCES payment_attempts(id),
    credential_id   UUID REFERENCES credentials(id),
    idempotency_key TEXT NOT NULL,
    request_digest  TEXT NOT NULL,
    status          TEXT NOT NULL CHECK (status IN
                     ('prepared','in_progress','succeeded','failed','unknown')),
    prepared_payload BYTEA,
    external_ref    TEXT,
    response_redacted JSONB,
    failure_class   TEXT,
    submitted_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    confirmed_at    TIMESTAMPTZ,
    reconciled_at   TIMESTAMPTZ,
    UNIQUE (rail, operation_type, idempotency_key)
);

CREATE TABLE reconciliation_cases (
    id              UUID PRIMARY KEY,
    attempt_id      UUID NOT NULL UNIQUE REFERENCES payment_attempts(id),
    reason          TEXT NOT NULL,
    status          TEXT NOT NULL CHECK (status IN ('open','resolved')),
    opened_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    next_attempt_at TIMESTAMPTZ,
    attempts        INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    assigned_to     TEXT,
    resolution      TEXT,
    resolved_by     TEXT,
    resolved_at     TIMESTAMPTZ
);

CREATE TABLE outcome_verifications (
    id              UUID PRIMARY KEY,
    mission_id      UUID NOT NULL REFERENCES mandates(id),
    task_id         UUID NOT NULL,
    attempt_id      UUID NOT NULL,
    quality_bp      INTEGER NOT NULL CHECK (quality_bp BETWEEN 0 AND 10000),
    elapsed_ms      INTEGER NOT NULL CHECK (elapsed_ms >= 0),
    verdict         TEXT NOT NULL CHECK (verdict IN ('pass','fail')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (task_id, mission_id) REFERENCES procurement_tasks (id, mission_id),
    FOREIGN KEY (attempt_id, mission_id) REFERENCES payment_attempts (id, mission_id)
);
"""

_IDEMPOTENCY_WEBHOOKS = """
CREATE TABLE idempotency_keys (
    scope           TEXT NOT NULL,           -- e.g. 'create_mission', 'run_mission'
    key             TEXT NOT NULL,
    request_hash    TEXT NOT NULL,           -- canonical request fingerprint
    status          TEXT NOT NULL CHECK (status IN ('in_progress','completed','failed')),
    http_status     INTEGER,
    response        JSONB,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (scope, key)                 -- org_id joins the PK with tenancy (ADR-004)
);

CREATE TABLE rain_webhook_events (           -- transactional inbox, not just dedup
    event_id        TEXT PRIMARY KEY,
    payload_hash    TEXT NOT NULL,           -- same id + different hash = security incident
    status          TEXT NOT NULL CHECK (status IN ('received','processed','failed')),
    attempts        INTEGER NOT NULL DEFAULT 0,
    last_error      TEXT,
    received_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    processed_at    TIMESTAMPTZ,
    payload         JSONB NOT NULL
);
"""

_LEDGER = r"""
CREATE TABLE ledger_heads (
    mission_id  UUID PRIMARY KEY REFERENCES mandates(id),
    last_seq    BIGINT NOT NULL DEFAULT 0,
    last_hash   BYTEA NOT NULL DEFAULT '\x'
);

CREATE TABLE events (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    mission_id      UUID NOT NULL REFERENCES mandates(id),
    seq             BIGINT NOT NULL,
    type            TEXT NOT NULL,
    schema_version  SMALLINT NOT NULL DEFAULT 1,
    causation_id    TEXT,
    task_id         UUID,
    payment_id      UUID REFERENCES payment_proposals(id),
    trace_id        TEXT,
    payload         JSONB NOT NULL,
    prev_hash       BYTEA,
    hash            BYTEA NOT NULL CHECK (octet_length(hash) = 32),
    occurred_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (mission_id, seq)
);
CREATE TRIGGER events_append_only BEFORE UPDATE OR DELETE ON events
  FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
CREATE OR REPLACE FUNCTION notify_event() RETURNS trigger AS $$
BEGIN PERFORM pg_notify('events', NEW.id::text); RETURN NULL; END $$ LANGUAGE plpgsql;
CREATE TRIGGER events_notify AFTER INSERT ON events
  FOR EACH ROW EXECUTE FUNCTION notify_event();
"""

_AGENTS = """
CREATE TABLE agent_definitions (
    id              UUID PRIMARY KEY,
    name            TEXT NOT NULL UNIQUE,
    description     TEXT NOT NULL,
    rules           JSONB NOT NULL DEFAULT '[]',
    status          TEXT NOT NULL CHECK (status IN
                     ('draft','evaluating','active','frozen')),
    active_prompt_version_id UUID,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE prompt_versions (
    id              UUID PRIMARY KEY,
    agent_id        UUID NOT NULL REFERENCES agent_definitions(id),
    version         INTEGER NOT NULL CHECK (version > 0),
    content         TEXT NOT NULL,
    content_hash    TEXT NOT NULL,
    boilerplate_hash TEXT NOT NULL,
    langfuse_prompt_ref TEXT,
    eval_report     JSONB,
    gated_at        TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (agent_id, version),
    UNIQUE (agent_id, id)
);
ALTER TABLE agent_definitions ADD CONSTRAINT active_prompt_same_agent
  FOREIGN KEY (id, active_prompt_version_id) REFERENCES prompt_versions (agent_id, id);

-- immutability: only NULL->value transitions of gated_at / eval_report allowed.
CREATE OR REPLACE FUNCTION assert_prompt_version_immutable() RETURNS trigger AS $$
BEGIN
    IF (to_jsonb(NEW) - 'gated_at' - 'eval_report')
       IS DISTINCT FROM (to_jsonb(OLD) - 'gated_at' - 'eval_report') THEN
        RAISE EXCEPTION 'prompt_versions is immutable except gated_at/eval_report'
            USING ERRCODE = '23514';
    END IF;
    IF OLD.gated_at IS NOT NULL AND NEW.gated_at IS DISTINCT FROM OLD.gated_at THEN
        RAISE EXCEPTION 'prompt_versions.gated_at may only transition from NULL'
            USING ERRCODE = '23514';
    END IF;
    IF OLD.eval_report IS NOT NULL
       AND NEW.eval_report IS DISTINCT FROM OLD.eval_report THEN
        RAISE EXCEPTION 'prompt_versions.eval_report may only transition from NULL'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER prompt_versions_immutable BEFORE UPDATE ON prompt_versions
  FOR EACH ROW EXECUTE FUNCTION assert_prompt_version_immutable();
CREATE TRIGGER prompt_versions_no_delete BEFORE DELETE ON prompt_versions
  FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

CREATE TABLE spend_grants (
    id              UUID PRIMARY KEY,
    agent_id        UUID NOT NULL REFERENCES agent_definitions(id),
    mission_id      UUID REFERENCES mandates(id),    -- NULL = org-level envelope
    max_per_task_minor BIGINT NOT NULL CHECK (max_per_task_minor >= 0),
    max_total_minor BIGINT CHECK (max_total_minor >= 0),  -- NULL = per-task cap only
    currency        CHAR(3) NOT NULL DEFAULT 'USD' CHECK (currency = 'USD'),
    granted_by      TEXT NOT NULL,
    revoked_at      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX one_active_mission_grant
  ON spend_grants (agent_id, mission_id)
  WHERE revoked_at IS NULL AND mission_id IS NOT NULL;
CREATE UNIQUE INDEX one_active_org_grant
  ON spend_grants (agent_id) WHERE revoked_at IS NULL AND mission_id IS NULL;

CREATE TABLE grant_reservations (            -- consumable-envelope accounting
    id              UUID PRIMARY KEY,
    grant_id        UUID NOT NULL REFERENCES spend_grants(id),
    proposal_id     UUID NOT NULL UNIQUE REFERENCES payment_proposals(id),
    amount_minor    BIGINT NOT NULL CHECK (amount_minor > 0),
    status          TEXT NOT NULL CHECK (status IN ('reserved','committed','released')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""

# §4 index & FK inventory (FKs do NOT auto-index in PostgreSQL).
_INDEXES = """
CREATE INDEX ix_procurement_tasks_mission ON procurement_tasks (mission_id);
CREATE INDEX ix_budget_pools_mission ON budget_pools (mission_id);
CREATE INDEX ix_budget_pools_parent ON budget_pools (parent_id);
CREATE INDEX ix_accounts_mission ON accounts (mission_id);
CREATE INDEX ix_journal_lines_account ON journal_lines (account_id);
CREATE INDEX ix_journals_mission ON journals (mission_id);
CREATE INDEX ix_journals_proposal ON journals (proposal_id);
CREATE INDEX ix_provider_offers_mission ON provider_offers (mission_id);
CREATE INDEX ix_provider_offers_provider ON provider_offers (provider_id);
CREATE INDEX ix_auditions_mission ON auditions (mission_id);
CREATE INDEX ix_auditions_provider ON auditions (provider_id);
CREATE INDEX ix_auditions_attempt ON auditions (attempt_id);
CREATE INDEX ix_auditions_task ON auditions (task_id);
CREATE INDEX ix_payment_proposals_mission ON payment_proposals (mission_id);
CREATE INDEX ix_payment_proposals_task ON payment_proposals (task_id);
CREATE INDEX ix_payment_proposals_offer ON payment_proposals (offer_id);
CREATE INDEX ix_policy_evaluations_proposal ON policy_evaluations (proposal_id);
CREATE INDEX ix_approval_decisions_proposal ON approval_decisions (proposal_id);
CREATE INDEX ix_payment_attempts_proposal ON payment_attempts (proposal_id);
CREATE INDEX ix_rail_operations_proposal ON rail_operations (proposal_id);
CREATE INDEX ix_rail_operations_attempt ON rail_operations (attempt_id);
CREATE INDEX ix_outcome_verifications_mission ON outcome_verifications (mission_id);
CREATE INDEX ix_outcome_verifications_attempt ON outcome_verifications (attempt_id);
CREATE INDEX ix_events_payment ON events (payment_id);
CREATE INDEX ix_prompt_versions_agent ON prompt_versions (agent_id);
CREATE INDEX ix_spend_grants_mission ON spend_grants (mission_id);
CREATE INDEX ix_grant_reservations_grant ON grant_reservations (grant_id);
"""
# events(mission_id, seq) UNIQUE and the spend_grants partial uniques are created
# with their tables above; agent partials cover the spend_grants(agent_id) need.

# §0/§8 access posture: financial history is immutable for app_rw even without
# the triggers (defense in depth); TRUNCATE is revoked explicitly because it
# bypasses row-level triggers. prompt_versions keeps UPDATE — its trigger gates
# updates down to NULL->value transitions of gated_at/eval_report.
_GRANTS = """
GRANT USAGE ON SCHEMA public TO app_rw;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_rw;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_rw;
REVOKE UPDATE, DELETE, TRUNCATE ON journals, journal_lines, events,
  policy_evaluations, approval_decisions FROM app_rw;
REVOKE DELETE, TRUNCATE ON prompt_versions FROM app_rw;
REVOKE TRUNCATE ON ALL TABLES IN SCHEMA public FROM app_rw;
GRANT USAGE, CREATE ON SCHEMA public TO migrator;
"""

_UPGRADE_STEPS: tuple[str, ...] = (
    _ROLES,
    _MISSION_CORE,
    _POOLS_ACCOUNTS,
    _JOURNAL,
    _ASSERT_JOURNAL_VALID,
    _PROVIDERS_EVIDENCE,
    _PROPOSALS_POLICY,
    _ATTEMPTS_RAIL,
    _IDEMPOTENCY_WEBHOOKS,
    _LEDGER,
    _AGENTS,
    _INDEXES,
    _GRANTS,
)

# Reverse dependency order; the two circular FKs (proposals<->evaluations and
# agent_definitions<->prompt_versions) are broken by dropping their ALTER-added
# constraints first. Roles are cluster-scoped and intentionally left in place
# (re-created idempotently on upgrade).
_DOWNGRADE_STEPS: tuple[str, ...] = (
    "REVOKE ALL ON ALL TABLES IN SCHEMA public FROM app_rw",
    "REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM app_rw",
    "REVOKE USAGE ON SCHEMA public FROM app_rw",
    "DROP VIEW account_balances",
    "DROP TABLE grant_reservations",
    "DROP TABLE spend_grants",
    "ALTER TABLE agent_definitions DROP CONSTRAINT active_prompt_same_agent",
    "DROP TABLE prompt_versions",
    "DROP TABLE agent_definitions",
    "DROP TABLE events",
    "DROP TABLE ledger_heads",
    "DROP TABLE rain_webhook_events",
    "DROP TABLE idempotency_keys",
    "DROP TABLE outcome_verifications",
    "DROP TABLE reconciliation_cases",
    "DROP TABLE rail_operations",
    "DROP TABLE credentials",
    "DROP TABLE payment_receipts",
    "DROP TABLE auditions",
    "DROP TABLE payment_attempts",
    "ALTER TABLE payment_proposals DROP CONSTRAINT current_evaluation_fk",
    "DROP TABLE policy_evaluations",
    "DROP TABLE approval_decisions",
    "DROP TABLE journal_lines",
    "DROP TABLE journals",
    "DROP TABLE payment_proposals",
    "DROP TABLE selection_decisions",
    "DROP TABLE evidence_plans",
    "DROP TABLE provider_offers",
    "DROP TABLE procurement_tasks",
    "DROP TABLE providers",
    "DROP TABLE accounts",
    "DROP TABLE budget_pools",
    "DROP TABLE mandates",
    "DROP FUNCTION assert_journal_valid()",
    "DROP FUNCTION assert_prompt_version_immutable()",
    "DROP FUNCTION notify_event()",
    "DROP FUNCTION forbid_mutation()",
)


def upgrade() -> None:
    for step in _UPGRADE_STEPS:
        op.execute(step)


def downgrade() -> None:
    for step in _DOWNGRADE_STEPS:
        op.execute(step)
