# Research 06 — Architecture, Database, Streaming, Testing

**Scope:** Clean Architecture + DDD layout for the ProcureGraph FastAPI monolith, PostgreSQL 16
schema for financial correctness, event streaming choice, and the 100%-coverage testing strategy.
Recommendations are explicit and marked **VERIFIED** (checked against live sources this session)
or **INFERRED** (design judgment from established literature / prior knowledge).

**TL;DR of recommendations**

| Decision | Recommendation |
|---|---|
| DI | Manual composition root + FastAPI `Depends` only at the HTTP edge. No DI framework. |
| Persistence | Repository + Unit of Work over SQLAlchemy 2.0 async, Cosmic-Python style. |
| Money | `BIGINT` minor units + currency code; rail-native units stored alongside on receipts. |
| Budget accounting | Double-entry journal (balanced legs) over per-pool accounts (available/reserved/spent). |
| Locking | `SELECT ... FOR UPDATE` on the pool's account rows for reserve/commit. No optimistic retry loops. |
| Eventing | **No Kafka/Redpanda.** Append-only `events` table doubling as outbox + `LISTEN/NOTIFY` + SSE. |
| Saga | LangGraph graph *is* the saga orchestrator; explicit compensation nodes; domain state machine is source of truth. |
| Coverage | `coverage.py` with `branch = true`, `fail_under = 100` on backend; Vitest v8 thresholds on frontend logic; Playwright for 3 demo journeys with **no** coverage gate. |

---

## (a) Clean Architecture + DDD structure

### Layering and proposed repo tree

Four layers, dependency arrows point inward only (Clean Architecture / Cosmic Python ch. 2–6:
domain knows nothing; application defines ports; infrastructure implements them; interfaces
translate HTTP/CLI to use-case calls). **INFERRED** (standard literature, applied to our domain).

```
procuregraph/
├── docker-compose.yml
├── backend/
│   ├── pyproject.toml
│   ├── alembic/                      # migrations (excluded from coverage)
│   ├── src/procuregraph/
│   │   ├── domain/                   # pure Python 3.12, zero third-party imports
│   │   │   ├── shared/               # Money, Ids, DomainEvent base, Clock protocol
│   │   │   ├── mandate/              # Mandate aggregate (compiled mandate, targets)
│   │   │   ├── budget/               # BudgetPool aggregate + journal entities
│   │   │   ├── payment/              # PaymentProposal aggregate + state machine
│   │   │   ├── evidence/             # EvidenceLedger aggregate (append-only)
│   │   │   └── policy/               # Specification objects → ALLOW/BLOCK/ESCALATE
│   │   ├── application/
│   │   │   ├── ports/                # Protocols: PaymentRailPort, CardIssuerPort,
│   │   │   │                         #   MandateCompilerPort (LLM), ProviderDirectoryPort,
│   │   │   │                         #   UnitOfWork, EventPublisher
│   │   │   ├── use_cases/            # compile_mandate, run_benchmarks, score_providers,
│   │   │   │                         #   propose_payment, execute_payment, verify_outcome,
│   │   │   │                         #   reconcile
│   │   │   └── dto.py
│   │   ├── infrastructure/
│   │   │   ├── db/                   # SQLAlchemy models, repositories, SqlAlchemyUoW, outbox
│   │   │   ├── rails/x402/           # real Monad testnet adapter
│   │   │   ├── rails/rain/           # mock Rain card adapter (typed port; swap 1 file later)
│   │   │   ├── llm/                  # OpenAI gpt-4o-mini adapter behind MandateCompilerPort
│   │   │   ├── graph/                # LangGraph wiring: nodes call use cases only
│   │   │   └── telemetry/            # OTel setup, correlation-id middleware
│   │   ├── interfaces/
│   │   │   ├── api/                  # FastAPI routers, Pydantic schemas, SSE endpoint
│   │   │   └── cli/                  # demo driver script
│   │   └── composition.py            # THE composition root (see DI below)
│   └── tests/
│       ├── unit/                     # domain + application (fakes, no IO)
│       ├── integration/              # testcontainers Postgres, adapter contracts
│       └── e2e/                      # full demo flow against docker compose
├── frontend/
│   ├── src/                          # React + Vite + TS
│   ├── vitest.config.ts
│   └── e2e/                          # Playwright specs
└── providers-mock/                   # ExactFlow / BudgetFlow / LegacyBatch mock services
```

### Aggregates (Vernon's rules applied)

Vaughn Vernon's aggregate design rules (*Implementing DDD*, ch. 10 / "Effective Aggregate
Design" essays): keep aggregates small, reference other aggregates by ID only, modify **one
aggregate per transaction**, use domain events for cross-aggregate consistency. **INFERRED**
(canonical literature; not re-verified this session).

- **Mandate** (root): raw prompt, compiled typed mandate (quality target, deadline, budget
  split), status. Invariant: pool allocations sum to ≤ total budget. References pools by ID.
- **BudgetPool** (root — its own aggregate, *not* inside Mandate): the transactional money
  boundary. Three pools per mandate (`benchmark`, `purchase`, `contingency` — the brief's
  $1/$15/$4). Operations: `reserve`, `commit`, `release`, `transfer_from_contingency`.
  Invariant: available balance never negative. Kept separate from Mandate precisely so a
  payment touches one small aggregate under lock, not the whole mandate.
- **PaymentProposal** (root): who/what/how-much/which-rail + explicit state machine
  (below). References Mandate, BudgetPool, Provider by ID. Policy verdict is recorded on it.
- **EvidenceLedger**: modeled as an append-only event stream rather than a classic mutable
  aggregate — its single invariant is "append only, hash-chained, per-mandate sequence."
  In code it is a thin domain service over the `events` table (see DDL). Treating a pure log
  as a rich aggregate would add ceremony with no invariants to protect. **INFERRED.**

Cross-aggregate flows (e.g., "commit pool funds when payment settles") go through domain
events → outbox → a same-process handler, never by mutating two aggregates in one use case
body. Exception we consciously allow: reserve-funds + create-proposal commit in one DB
transaction via the UoW, because atomicity there is a financial-correctness requirement and
both writes are in the same database (the pragmatic monolith relaxation Cosmic Python itself
makes in ch. 8). **INFERRED.**

### Repository + Unit of Work (SQLAlchemy 2.0 async)

Cosmic-Python pattern (chapters 2 and 6), adapted to async SQLAlchemy 2.0 — community
examples of exactly this stack exist and were checked. **VERIFIED** that async SQLAlchemy 2.0
with `async_sessionmaker` + repository/UoW over FastAPI is current, well-documented practice
([seapagan example](https://seapagan.github.io/fastapi_async_sqlalchemy2_example/),
[patterns article](https://chaoticengineer.hashnode.dev/fastapi-sqlalchemy),
[DDD example repo](https://github.com/NEONKID/fastapi-ddd-example)).

```python
# application/ports/uow.py  — port (Protocol, no SQLAlchemy import)
class UnitOfWork(Protocol):
    mandates: MandateRepository
    pools: BudgetPoolRepository
    proposals: PaymentProposalRepository
    async def __aenter__(self) -> "UnitOfWork": ...
    async def __aexit__(self, *exc) -> None: ...   # rollback if not committed
    async def commit(self) -> None: ...            # also flushes outbox rows

# infrastructure/db/uow.py — adapter
class SqlAlchemyUoW:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]): ...
    async def commit(self):
        for agg in self._seen:                      # collect domain events
            for ev in agg.pull_events():
                self.session.add(EventRow.from_domain(ev))   # outbox = events table
        await self.session.commit()
```

Key detail: `commit()` writes the aggregates' domain events into the `events` table **in the
same transaction** — that is the whole outbox pattern; no separate publisher process is needed
because `NOTIFY` fires on commit (see section c). Repositories return domain objects, not ORM
rows; use imperative mapping or explicit `to_domain()/from_domain()` converters so `domain/`
stays import-clean. For a 2-day build, explicit converters are less magic than imperative
mapping and easier to hit 100% coverage on. **INFERRED.**

### DI recommendation: manual composition root + FastAPI Depends at the edge

| Option | Verdict |
|---|---|
| `dependency-injector` | Mature but heavyweight (containers, wiring, C extension); had a documented development gap 2022→2024 before picking back up. Overkill for one composition root. |
| `punq` | Minimal registry, fine — but it only replaces ~30 lines of hand-written wiring and adds a dependency + one more concept for reviewers. |
| FastAPI `Depends` everywhere | Leaks the web framework into application/domain layers; use cases become untestable without FastAPI; violates the dependency rule. |
| **Manual composition root (recommended)** | One `composition.py` builds settings → engine → session factory → adapters → use cases inside the FastAPI lifespan, stashes the container dataclass on `app.state`. Routers get it via a 3-line `Depends(get_container)`. Fully typed, zero libraries, trivial to override in tests. |

**VERIFIED** that the ecosystem is fragmented (dependency-injector, punq, injector, dishka,
FastDepends all active) with no consensus winner, and that dependency-injector's maintenance
history is spotty — which is exactly why a hackathon monolith should not bet on any of them
([awesome-dependency-injection-in-python](https://github.com/sfermigier/awesome-dependency-injection-in-python),
[dependency-injector docs](https://python-dependency-injector.ets-labs.org/),
[Beyond FastAPI's Depends](https://medium.com/@guillaume.launay/dependency-injection-in-python-beyond-fastapis-depends-eec237b1327b)).
The recommendation itself is **INFERRED** (judgment call).

### Which pattern goes where

- **State machine — PaymentProposal lifecycle (domain layer).**
  `PROPOSED → POLICY_ALLOWED | POLICY_BLOCKED | POLICY_ESCALATED`;
  `POLICY_ALLOWED → RESERVED → EXECUTING → SETTLED | FAILED`; `FAILED → COMPENSATED`.
  Implement as an `Enum` + explicit allowed-transitions dict + a `transition()` method that
  raises `InvalidTransition` — ~20 lines, trivially 100% branch-coverable, no library.
  LangGraph orchestrates the *flow*; the aggregate's state machine is the *source of truth*
  and rejects any transition LangGraph shouldn't have asked for (defense in depth against
  LLM-driven control flow). **INFERRED.**
- **Strategy — rail routing (application/infrastructure boundary).** `PaymentRailPort`
  protocol with two strategies, `X402Rail` and `RainCardRail`; a `RailRouter` picks by the
  provider's declared payment method. Adding a rail = adding an adapter, nothing else changes
  (classic GoF Strategy behind a hexagonal port). **INFERRED.**
- **Specification — spend policy (domain layer).** Each rule is a small object with
  `is_satisfied_by(proposal, context) -> Verdict(reason)`: `MerchantAllowlisted`,
  `WithinEnvelope`, `PoolHasFunds`, `RelevantToMandate`, `NoRecurring`, `CardNotExpired`.
  The policy engine AND-combines them and maps failures to BLOCK or ESCALATE tiers; every
  verdict carries machine-readable reasons that go straight into the evidence ledger and the
  demo's "BLOCKED" moment. Specification is the right pattern because the demo must *display
  which rule fired* — a boolean blob can't. (Evans/Fowler specification pattern.) **INFERRED.**
- **Outbox — event publication (infrastructure).** As above: domain events are persisted in
  the same transaction as state changes; `NOTIFY` on commit wakes the SSE broadcaster.
  **VERIFIED** pattern viability (sources in section c).
- **Saga — the payment flow (application, orchestrated by LangGraph).** This is an
  *orchestration-style* saga, not choreography: the LangGraph procurement graph invokes use
  cases as steps, and each money-moving step has an explicit compensation
  (`release_reservation`, `void_card`, `freeze_worker_authority`). Do **not** add a saga
  framework; persist saga progress simply as the LangGraph checkpoint + proposal states.
  **INFERRED** (Cosmic Python ch. 11–12 event-driven chapters + Vernon's process-manager
  guidance, applied at demo scale).

---

## (b) PostgreSQL 16 schema for financial correctness

### Money representation

Canonical budget currency is USD. Store **`BIGINT` minor units** (cents) + `currency CHAR(3)`
— exact, fast, no float ever, no `NUMERIC` rounding-mode ambiguity in app code. Rail-native
amounts (USDC has 6 decimals on-chain) are stored on the receipt/attempt rows as
`rail_amount NUMERIC(38, 0)` base units + `rail_currency`, with the USD↔USDC peg pinned to
1:1 in config for the demo. Domain `Money` value object holds `(amount_minor: int, currency)`
and refuses cross-currency arithmetic. **INFERRED** (standard financial-systems practice;
`BIGINT` cents comfortably covers the $20 demo and far beyond).

### Double-entry budget accounting

Per pool, three **accounts**: `available`, `reserved`, `spent`. Every money movement is a
**journal** with ≥2 balanced legs (debits = credits), enforced by a deferred constraint
trigger. Reserve = move available→reserved; commit = reserved→spent; release =
reserved→available; contingency top-up = transfer between pools' available accounts.
Balances are a `SUM` view, never a mutable column — so the ledger *is* the balance and cannot
drift. **INFERRED** (textbook double-entry; sized for the demo).

### Draft DDL

```sql
-- ============ mandate & pools ============
CREATE TABLE mandates (
    id              UUID PRIMARY KEY,
    status          TEXT NOT NULL CHECK (status IN
                     ('draft','active','completed','frozen','failed')),
    raw_prompt      TEXT NOT NULL,
    compiled        JSONB,                          -- typed mandate from LLM, validated
    quality_target  NUMERIC(5,2),
    deadline_secs   INTEGER,
    budget_minor    BIGINT NOT NULL CHECK (budget_minor > 0),
    currency        CHAR(3) NOT NULL DEFAULT 'USD',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE budget_pools (
    id              UUID PRIMARY KEY,
    mandate_id      UUID NOT NULL REFERENCES mandates(id),
    kind            TEXT NOT NULL CHECK (kind IN ('benchmark','purchase','contingency')),
    allocated_minor BIGINT NOT NULL CHECK (allocated_minor >= 0),
    currency        CHAR(3) NOT NULL DEFAULT 'USD',
    UNIQUE (mandate_id, kind)                       -- exactly one pool of each kind
);

CREATE TABLE accounts (
    id              UUID PRIMARY KEY,
    pool_id         UUID NOT NULL REFERENCES budget_pools(id),
    kind            TEXT NOT NULL CHECK (kind IN ('available','reserved','spent')),
    UNIQUE (pool_id, kind)
);

-- ============ double-entry journal ============
CREATE TABLE journals (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    reason          TEXT NOT NULL CHECK (reason IN
                     ('allocate','reserve','commit','release','refund','transfer')),
    proposal_id     UUID,                           -- FK added below (created later)
    idempotency_key TEXT UNIQUE,                    -- one journal per business operation
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE journal_lines (
    journal_id      BIGINT NOT NULL REFERENCES journals(id),
    line_no         SMALLINT NOT NULL,
    account_id      UUID NOT NULL REFERENCES accounts(id),
    direction       TEXT NOT NULL CHECK (direction IN ('debit','credit')),
    amount_minor    BIGINT NOT NULL CHECK (amount_minor > 0),
    PRIMARY KEY (journal_id, line_no)
);

-- balanced-journal guardrail: debits = credits per journal
CREATE OR REPLACE FUNCTION assert_journal_balanced() RETURNS trigger AS $$
BEGIN
  IF (SELECT COALESCE(SUM(CASE direction WHEN 'debit' THEN amount_minor
                                         ELSE -amount_minor END), 0)
      FROM journal_lines WHERE journal_id = NEW.journal_id) <> 0 THEN
    RAISE EXCEPTION 'journal % is not balanced', NEW.journal_id;
  END IF;
  RETURN NULL;
END $$ LANGUAGE plpgsql;
CREATE CONSTRAINT TRIGGER journal_balanced
  AFTER INSERT ON journal_lines DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION assert_journal_balanced();

CREATE VIEW account_balances AS
  SELECT a.id AS account_id, a.pool_id, a.kind,
         COALESCE(SUM(CASE jl.direction WHEN 'credit' THEN jl.amount_minor
                                        ELSE -jl.amount_minor END), 0) AS balance_minor
  FROM accounts a LEFT JOIN journal_lines jl ON jl.account_id = a.id
  GROUP BY a.id;

-- ============ proposals, attempts, cards ============
CREATE TABLE payment_proposals (
    id              UUID PRIMARY KEY,
    mandate_id      UUID NOT NULL REFERENCES mandates(id),
    pool_id         UUID NOT NULL REFERENCES budget_pools(id),
    provider_id     TEXT NOT NULL,
    rail            TEXT NOT NULL CHECK (rail IN ('x402','rain_card')),
    amount_minor    BIGINT NOT NULL CHECK (amount_minor > 0),
    currency        CHAR(3) NOT NULL DEFAULT 'USD',
    state           TEXT NOT NULL CHECK (state IN
                     ('proposed','policy_allowed','policy_blocked','policy_escalated',
                      'reserved','executing','settled','failed','compensated')),
    policy_verdict  JSONB,                          -- rule-by-rule reasons for the UI
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE journals
  ADD CONSTRAINT journals_proposal_fk FOREIGN KEY (proposal_id)
  REFERENCES payment_proposals(id);

CREATE TABLE payment_attempts (
    id              UUID PRIMARY KEY,
    proposal_id     UUID NOT NULL REFERENCES payment_proposals(id),
    idempotency_key TEXT NOT NULL UNIQUE,           -- sent to the rail, replay-safe
    status          TEXT NOT NULL CHECK (status IN
                     ('pending','submitted','confirmed','failed')),
    rail_ref        TEXT,                           -- monad tx hash / card auth id
    rail_amount     NUMERIC(38,0),                  -- native units (USDC 6dp base units)
    rail_currency   TEXT,
    request         JSONB NOT NULL,
    response        JSONB,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- guardrail: at most ONE non-failed attempt per proposal (partial unique index)
CREATE UNIQUE INDEX one_live_attempt_per_proposal
  ON payment_attempts (proposal_id) WHERE status <> 'failed';

CREATE TABLE cards (
    id              UUID PRIMARY KEY,
    proposal_id     UUID NOT NULL REFERENCES payment_proposals(id),
    merchant_lock   TEXT NOT NULL,
    limit_minor     BIGINT NOT NULL CHECK (limit_minor > 0),
    expires_at      TIMESTAMPTZ NOT NULL,
    state           TEXT NOT NULL CHECK (state IN ('active','used','voided','expired'))
);
-- guardrail: one active card per proposal
CREATE UNIQUE INDEX one_active_card_per_proposal
  ON cards (proposal_id) WHERE state = 'active';

-- ============ generic idempotency (API-level replay) ============
CREATE TABLE idempotency_keys (
    key             TEXT PRIMARY KEY,
    scope           TEXT NOT NULL,                  -- e.g. 'execute_payment'
    request_hash    TEXT NOT NULL,
    response        JSONB,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ============ append-only event ledger (doubles as outbox) ============
CREATE TABLE events (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    mandate_id      UUID NOT NULL,
    seq             BIGINT NOT NULL,                -- per-mandate sequence
    type            TEXT NOT NULL,
    payload         JSONB NOT NULL,
    task_id         TEXT, payment_id UUID,          -- correlation ids for OTel/UI
    prev_hash       TEXT, hash TEXT NOT NULL,       -- hash chain for tamper evidence
    occurred_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (mandate_id, seq)
);
CREATE OR REPLACE FUNCTION forbid_mutation() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'events ledger is append-only'; END $$ LANGUAGE plpgsql;
CREATE TRIGGER events_append_only
  BEFORE UPDATE OR DELETE ON events FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
-- belt & braces: REVOKE UPDATE, DELETE ON events FROM app_role;

CREATE OR REPLACE FUNCTION notify_event() RETURNS trigger AS $$
BEGIN PERFORM pg_notify('events', NEW.id::text); RETURN NULL; END $$ LANGUAGE plpgsql;
CREATE TRIGGER events_notify AFTER INSERT ON events
  FOR EACH ROW EXECUTE FUNCTION notify_event();
```

### Locking strategy for budget reservation — recommendation: `SELECT ... FOR UPDATE`

Reservation flow inside one UoW transaction:
1. `SELECT ... FOR UPDATE` the pool's `available` and `reserved` account rows (ordered by
   account id to avoid deadlocks).
2. Compute available balance from `account_balances` (or a locked `SUM`), assert
   `balance >= amount` in code **and** rely on the journal trigger as backstop.
3. Insert the balanced journal (available→reserved) with the operation's idempotency key.
4. Insert proposal state change + domain events; commit.

Rationale: contention is essentially zero (one mission, one orchestrator), so pessimistic
locks cost nothing, and correctness is locally obvious — no retry loops, no
`StaleDataError` handling, nothing extra to test. Optimistic versioning shines with many
concurrent writers and human-scale conflicts; that is not this demo. Keep SQLAlchemy's
`version_id_col` on `payment_proposals` anyway as cheap lost-update insurance (it's one
column and free to test). **INFERRED** (judgment; both strategies are standard).

---

## (c) Redpanda/Kafka vs Postgres outbox + LISTEN/NOTIFY + SSE

**Recommendation: no broker. Postgres events table (outbox) + `LISTEN/NOTIFY` + SSE.**

1. The brief *explicitly forbids* Kafka microservices ("Do not build: … Kafka
   microservices"). A broker would violate the locked spec, not just gold-plate it.
2. Scale is one process, one mandate, tens-to-hundreds of events per demo run. Kafka's wins
   (partitioned throughput, consumer groups, replay across services) solve problems we do
   not have, and add compose services, startup ordering, and live-demo failure modes.
3. Durability and ordering already come free: the `events` table is the durable log, and
   `(mandate_id, seq)` gives total order per mandate. `NOTIFY` fires **on commit**, so
   listeners only ever see committed facts — this is precisely the outbox guarantee.
   **VERIFIED** ([LISTEN/NOTIFY overview](https://medium.com/@fyrkov86/a-quick-look-at-postgres-listen-notify-dc41f91715ea),
   [FastAPI + NOTIFY + SSE example](https://github.com/v0id-user/Postgres-Reactive-SSE-Example),
   [SSE + NOTIFY writeup](https://tom.catshoek.dev/posts/postgres-sse/)).

Implementation notes (all **INFERRED** except where marked):
- **One** dedicated asyncpg `LISTEN` connection per backend process (started in the FastAPI
  lifespan), fanning out in-process to an `asyncio` broadcast hub that feeds
  `/missions/{id}/events` SSE via `sse-starlette`. Never one DB connection per SSE client —
  that is the documented scaling trap of NOTIFY. **VERIFIED** (scaling caveat appears in
  multiple sources above).
- `NOTIFY` payloads are size-limited (~8000 bytes) and fire-and-forget, so notify with the
  event **id only** and have the broadcaster read the row; on (re)connect, SSE clients send
  `Last-Event-ID` and the server replays from the table — this closes the missed-notification
  gap and makes the recorded-backup demo trivially resumable. **INFERRED** (limit is
  long-standing Postgres documented behavior; not re-verified this session).
- If we ever outgrow this: swap the broadcaster for Redis pub/sub or Redpanda behind the same
  `EventPublisher` port. The port makes the broker question reversible — another reason not
  to pay for it now.

---

## (d) Testing for 100% coverage

### Backend: pytest + coverage.py configuration

```toml
# pyproject.toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
addopts = "--cov=procuregraph --cov-branch --cov-config=pyproject.toml --cov-report=term-missing --cov-fail-under=100"

[tool.coverage.run]
source = ["src/procuregraph"]
branch = true
omit = ["*/alembic/*"]

[tool.coverage.report]
fail_under = 100
show_missing = true
skip_empty = true
exclude_also = [          # excluded lines must be genuinely unreachable/uninteresting
  "if TYPE_CHECKING:",
  "raise NotImplementedError",
  "@overload",
  '\.\.\.',
]
```

**VERIFIED**: `branch = true` + `fail_under = 100` in `pyproject.toml` is the supported
mechanism, and pytest-cov's config discovery is flaky enough that passing
`--cov-config=pyproject.toml` explicitly is the documented workaround
([pytest-cov config docs](https://pytest-cov.readthedocs.io/en/latest/config.html),
[coverage guide](https://learn.scientific-python.org/development/guides/coverage/),
[pytest-cov 2026 guide](https://qaskills.sh/blog/pytest-coverage-pytest-cov-guide-2026)).

### What to fake, what to mock, what to run for real

Cosmic-Python's stance: prefer **hand-rolled fakes** over mock objects for ports you own;
save mocks for third-party edges. **INFERRED** (book's ch. 3 + "London vs classicist" appendix).

| Layer | Approach |
|---|---|
| `domain/` | Pure unit tests, zero doubles. This is where 100% branch coverage is cheap — state-machine transitions, Money arithmetic, every specification rule's ALLOW/BLOCK/ESCALATE branch. |
| `application/` use cases | In-memory `FakeUoW` + fake repos (dicts) + fake rail/LLM ports. Tests read as user stories; no DB, milliseconds fast. |
| `infrastructure/db/` | Real Postgres via **testcontainers** (`testcontainers[postgres]`): session-scoped container, per-test transaction rollback or truncate. Covers repositories, UoW commit/rollback, outbox write, journal-balance trigger, append-only trigger, partial unique indexes — the DDL guardrails deserve real-DB tests, not mocks. **VERIFIED** current practice ([testcontainers-python](https://testcontainers-python.readthedocs.io/), [getting-started guide](https://testcontainers.com/guides/getting-started-with-testcontainers-for-python/)). |
| x402 adapter | `respx`/httpx mock transport for unit-level; one integration test against the local mock provider services; the *real* Monad testnet is exercised only in the demo path, never in CI. |
| Rain adapter | It is already a mock — contract-test it against the typed port so the real sandbox can swap in later. |
| LLM adapter | Recorded deterministic responses (fixture JSON), plus schema-validation tests of the compiled mandate. No live OpenAI in tests. |
| e2e | `docker compose up` + the CLI demo driver; assert final reconciliation: every payment maps mandate→task→provider→receipt→outcome and pools sum to the ledger. |

### Frontend: Vitest / Playwright split

- **Vitest** (jsdom + Testing Library) for components, hooks, and the SSE-event reducer, with
  v8 coverage and thresholds set to 100 for `src/lib` + `src/state` (pure logic) and a
  pragmatic per-glob threshold for presentational components; generated code excluded.
- **Playwright** for exactly the three demo-critical journeys: (1) happy path mandate→settle,
  (2) prompt-injection BLOCK moment renders with rule reasons, (3) live timeline streams over
  SSE. **No coverage gate on e2e** — sources are blunt that chasing coverage through e2e is a
  trap; e2e exists to protect the 3-minute demo. **VERIFIED** split-and-threshold approach is
  the current mainstream ([Vitest+Playwright strategy](https://www.techinterview.org/post/3233475391/frontend-testing-2026-vitest-playwright-visual-regression/),
  [merging coverage caveats](https://dev.to/kevinccbsg/two-test-runtimes-two-coverage-reports-one-fragile-merge-1h2a)).
  Do **not** attempt to merge Vitest+Playwright coverage reports — documented as fragile.

### Enforcing the gates

- **CI (GitHub Actions)**: two jobs. Backend: ruff + mypy + `pytest` (unit + testcontainers
  integration) with `--cov-fail-under=100`. Frontend: eslint + `tsc --noEmit` +
  `vitest run --coverage` with thresholds. Playwright runs as a third, non-blocking-on-
  coverage job. Merges blocked on all three.
- **pre-commit**: fast hooks only — ruff, ruff-format, mypy (incremental), and the *unit*
  test subset. Full coverage with testcontainers in pre-commit would make every commit
  minutes long; the coverage gate lives in CI. **INFERRED** (standard practice).
- **Honesty note on 100% branch coverage in 2 days**: it is achievable *only because* the
  architecture keeps `domain/` and `application/` pure and small — budget roughly 40% of
  build time for tests, write tests with the code (not after), and treat every
  `exclude_also` addition as a reviewed decision, not an escape hatch. **INFERRED.**

---

## VERIFIED vs INFERRED summary

| Claim | Status |
|---|---|
| Async SQLAlchemy 2.0 repo/UoW over FastAPI is well-trodden, documented practice | VERIFIED |
| DI library ecosystem fragmented; dependency-injector had a 2022–24 maintenance gap | VERIFIED |
| NOTIFY fires on commit; NOTIFY+SSE+FastAPI is a proven Kafka-free event spine | VERIFIED |
| One-listener-connection fan-out (not per-client LISTEN) is the correct scaling shape | VERIFIED |
| testcontainers-python (postgres module) with pytest/async fixtures is current practice | VERIFIED |
| `branch=true` + `fail_under=100` + explicit `--cov-config` is the right coverage setup | VERIFIED |
| Vitest-for-units / Playwright-for-journeys split; e2e coverage gates are an anti-pattern | VERIFIED |
| Aggregate boundaries, one-aggregate-per-transaction, events between aggregates (Vernon) | INFERRED (canonical literature) |
| Fakes-over-mocks for owned ports (Cosmic Python) | INFERRED (canonical literature) |
| BIGINT minor units for money; NUMERIC(38,0) for rail-native units | INFERRED |
| Double-entry journal with balanced-legs trigger; balances as views | INFERRED |
| SELECT FOR UPDATE over optimistic locking at this contention level | INFERRED (judgment) |
| NOTIFY ~8000-byte payload limit → notify id, read row, replay via Last-Event-ID | INFERRED (long-standing PG behavior) |
| Manual composition root over any DI framework | INFERRED (judgment) |

## Sources

- [Cosmic Python — Architecture Patterns with Python (Percival & Gregory)](https://www.cosmicpython.com/) — repo/UoW/aggregate/events/outbox chapters (background, not re-fetched)
- [seapagan: FastAPI + Async SQLAlchemy 2.0 example](https://seapagan.github.io/fastapi_async_sqlalchemy2_example/)
- [Patterns & Practices for SQLAlchemy 2.0 with FastAPI](https://chaoticengineer.hashnode.dev/fastapi-sqlalchemy)
- [NEONKID FastAPI DDD example](https://github.com/NEONKID/fastapi-ddd-example)
- [awesome-dependency-injection-in-python](https://github.com/sfermigier/awesome-dependency-injection-in-python)
- [Dependency Injector docs](https://python-dependency-injector.ets-labs.org/)
- [DI in Python beyond FastAPI Depends](https://medium.com/@guillaume.launay/dependency-injection-in-python-beyond-fastapis-depends-eec237b1327b)
- [Postgres LISTEN/NOTIFY overview](https://medium.com/@fyrkov86/a-quick-look-at-postgres-listen-notify-dc41f91715ea)
- [Postgres NOTIFY + SSE + FastAPI example repo](https://github.com/v0id-user/Postgres-Reactive-SSE-Example)
- [Real-time updates from Postgres with NOTIFY/LISTEN and SSE](https://tom.catshoek.dev/posts/postgres-sse/)
- [testcontainers-python docs](https://testcontainers-python.readthedocs.io/) · [guide](https://testcontainers.com/guides/getting-started-with-testcontainers-for-python/)
- [pytest-cov configuration docs](https://pytest-cov.readthedocs.io/en/latest/config.html)
- [Scientific Python coverage guide](https://learn.scientific-python.org/development/guides/coverage/)
- [pytest-cov 2026 guide](https://qaskills.sh/blog/pytest-coverage-pytest-cov-guide-2026)
- [Frontend testing 2026: Vitest + Playwright](https://www.techinterview.org/post/3233475391/frontend-testing-2026-vitest-playwright-visual-regression/)
- [Merging Vitest/Playwright coverage — fragility](https://dev.to/kevinccbsg/two-test-runtimes-two-coverage-reports-one-fragile-merge-1h2a)
