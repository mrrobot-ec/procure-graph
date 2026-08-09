# ProcureGraph Implementation Plan (master, rev 3)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task.
> This is the MASTER plan: subsystem-sized tasks with locked interfaces and exit criteria.
> Each phase gets its detailed TDD micro-plan (failing test → implement → pass → commit)
> in `docs/plan/phases/` at execution start. Design authority: `docs/design/*.md` at
> their CURRENT header revisions (spec rev 3, architecture rev 3/topology rev 5,
> **database rev 4 — the consolidated complete DDL; research is evidence only**,
> standards rev 2); evidence: `docs/research/*.md`; dispositions:
> `docs/review/REVISIONS.md`.

**Goal:** a fully built, 100%-covered, observable ProcureGraph reference implementation
with **feature freeze Thu Aug 6 EOD**; Friday is exclusively hardening, recording, and
pitch; the hackathon weekend is polish + Rain sandbox swap + pitch.

**Architecture / Tech Stack:** see design/01. Pins: Python 3.12, langgraph~=1.2.10,
langgraph-checkpoint-postgres~=3.1.1 (+explicit langgraph-checkpoint>=4.1,<5),
langchain-openai~=1.4.1 (gpt-4o-mini), x402[fastapi,httpx,evm]==2.17.0, SQLAlchemy 2.0
async + psycopg3, PostgreSQL 16, Alembic, structlog, OTel + Langfuse v3 self-hosted,
sse-starlette, React+Vite+TS, Vitest, Playwright, Docker Compose, uv, ruff, mypy,
pytest+testcontainers, import-linter.

## Global Constraints

- LLM proposes; deterministic policy engine decides; settled proposals immutable; new
  spend = new proposal (design/04).
- Money = int minor units; quality = int basis points; states = lowercase strings;
  `mission_id` ≡ mandate UUID everywhere.
- 100% branch coverage: all authored backend + all authored frontend code; exclusions
  enumerated in gate configs; pragmas reviewed.
- Idempotency on every external payment op (x402 AND Rain incl. freeze/retire; webhook
  dedup). Ledger appends serialized via locked `ledger_heads`.
- Telemetry bootstrapped in Phase 0; every subsystem task's exit includes span/log/ledger
  assertions ("observability on every path" is built-in, not retrofitted — review B14).
- **Every file, class, and function complies with design/07-code-standards.md** (SOLID
  mapped to enforced rules: one public concept per file, many small domain files per the
  normative §2 tree, consumer-driven segregated ports per §4, complexity caps, typed
  errors, mypy --strict). The §6 review-rejection checklist is the definition of done for
  every task; violating code is refactored, not merged.
- x402: v2 only, `exact`, `PAYMENT-*` headers, facilitator ladder official→self-hosted→
  mock (all three contract-tested), USDC `0x534b…43A3`, `eip155:10143`.
- Rain: normative contract = research/01 §§4–5 in full; issuer swap = one file;
  merchant simulator is an explicitly mock-only port (design/01 §7).
- Demo <3 min cold start, deterministic, seeded; recorded backup mandatory.
- Conventional commits at every green micro-cycle.

## Dated critical path (review B2)

| Date | Must be true by EOD |
|---|---|
| Mon Aug 3 | Phase 0 done: scaffold + CI + telemetry bootstrap + wallets funded + organizer email sent |
| Tue Aug 4 | **Vertical slice**: UI → API → one real paid x402 call (testnet) → ledger row → SSE timeline renders it. One $0.01 real settlement verified via RPC. Domain core green |
| Wed Aug 5 | Persistence + both rails + policy engine complete; graph happy-path + block-path pass |
| Thu Aug 6 | **Feature freeze EOD**: agent registry, UI panels, evals, observability acceptance all green |
| Fri Aug 7 | Hardening only: demo driver, `make demo-verify` manifest green twice cold, backup video recorded, pitch assets |
| Sat–Sun | Venue: Rain sandbox swap (issuer file), stretch items, rehearsal, submission |

---

## Phase 0 — Foundations (Mon Aug 3)

### Task 0.1: Repo scaffold + toolchain + architecture gates
**Files:** `backend/pyproject.toml` (uv, pins above), package tree per design/01 §2,
`frontend/` (Vite React-TS), `providers-mock/`, `docker-compose.yml` (api, web,
postgres:16, providers-mock, self-hosted facilitator [Task 3.2], langfuse via vendored
`include:`), `.github/workflows/ci.yml` (3 jobs per design/06 §5 incl. import-linter +
lockfile audit), `.pre-commit-config.yaml`, `Makefile` (`dev test eval demo demo-verify
canary backup restore`), `.env.example`, and the full design/07 §5 enforcement stack:
`importlinter.cfg` (all four contracts incl. sibling-aggregate independence), ruff with
complexity caps (`C901≤8`, `PLR0912/0913/0915`), `mypy --strict`, Hypothesis (property
suites for Money/journal/transitions/hash-chain land with Phase 1), `pip-audit`, the
tests-mirror-source CI check, eslint strict + one-component-per-file on the frontend.
Application layer scaffolds by capability (`procurement/ payment/ verification/
agents/`), NO global dto.py (design/07 §2).
Backend/frontend images are multi-stage and run as non-root (cheap now; full container
hardening is ADR-004 roadmap).
**Exit:** `make dev` boots everything; `/healthz` 200; CI green on empty suites;
`uv.lock` committed; import-linter contracts active.

### Task 0.2: Telemetry bootstrap (moved from Phase 5 — review B14)
**Files:** `infrastructure/telemetry/` per research/05 §c1–c2 (TracerProvider→Langfuse
order, auto-instrumentation, structlog trace-context processor, correlation middleware),
`/metrics` instrumentator.
**Exit:** a probe request produces one Langfuse trace with FastAPI+httpx spans and a JSON
log line carrying the same trace_id.

### Task 0.3: Wallets + canaries + spare key
**Files:** `scripts/canary.py`, `scripts/fund_check.py`.
**Steps:** generate buyer + seller + **spare buyer** + facilitator-signer keys; fund
buyer+spare USDC (faucet.circle.com), MON for facilitator signer + buyers
(faucet.monad.xyz) TONIGHT.
**Exit:** `make canary` green (facilitator `/supported` lists `eip155:10143`+`exact`;
buyer & spare USDC > $2; signer MON > 0). Runs daily. A real $0.01 settlement executes by
Tue (Task 3.2 smoke).

### Task 0.4: Organizer email (human task)
Sandbox + docs access code, scoped-card fields/ACL beta, ~20-min expiry, webhook scheme +
`declinedReason` vocabulary + latency, idempotency header, Monad funding chain, pre-built
code rule. (Question banks: research/01 §6, research/02 §e.)

## Phase 1 — Domain core (Mon night → Tue Aug 4)

### Task 1.1: shared kernel — `Money`, ids, `DomainEvent`, `Clock`
**Produces:** `Money(amount_minor: int, currency: str)` refusing cross-currency math;
`MissionId/TaskId/PaymentId/AgentId` NewTypes; quality helpers (`bp` int type).
**Exit:** 100% branch unit tests.

### Task 1.2: `Mandate` + `BudgetPool` aggregates (+ optional `parent_id` nesting, depth ≤3)
**Produces:** `Mandate.compile_from(dto)` re-deriving pool sums; `BudgetPool.reserve/
commit/release/transfer_from_contingency` → balanced `JournalEntry` VOs incl. the
**funding account** legs per design/02 §2 table.
**Exit:** every invariant branch incl. funding-identity (funding balance = −allocated).

### Task 1.3: `PaymentProposal` state machine (lowercase states, design/01 §5)
**Exit:** full transition matrix incl. immutability of `settled` (new-proposal rule).

### Task 1.4: Policy engine — rule algebra per design/04 Layer 1 (rev 2)
**Produces:** rules returning `pass|fail(reason, severity)`; engine mapping to
security-BLOCK / validation-reject / ESCALATE; `Verdict` with machine-readable reasons.
**Exit (TDD-first):** BOTH canonical attack cases pinned — $97 over-budget → BLOCK with
`[merchant_not_allowed, over_envelope, outside_mandate_scope]`; **$5 within-budget →
`WithinEnvelope` PASSES yet BLOCK** with `[merchant_not_allowed, outside_mandate_scope,
task_link_missing]` (the headline security claim: budget alone is insufficient); every
rule's reachable branches; engine-level escalate triggers tested separately (review B21);
validation reject provably does NOT freeze.

### Task 1.5: EvidenceLedger domain service (hash chain over ledger-head sequence)
**Exit:** chain-tamper test; append API takes (mission_id, event, head) — serialization
itself is Phase 2.

## Phase 2 — Application layer + persistence + events (Tue Aug 4 → Wed Aug 5)

### Task 2.1: Application use cases + ports + DTOs (**new — review B1; graph review adds**)
**Produces:** all ports of design/01 §2 and use cases `compile_mandate,
discover_providers, decide_evidence_plan, run_audition (→ typed
AuditionResult = Success(evidence_id) | Failure(provider_id, stage, retryable,
payment_consumed)), assess_evidence_quorum, score_providers, propose_payment,
**authorize_and_reserve** (ONE UoW: ordered row locks → policy re-check → verdict →
reservation journal → `reserved`; also the escalation re-entry target with typed
approval payload — design/01 §6 correction 7), prepare_rail, execute_payment,
confirm_settlement, reconcile_rail_status (BRANCHING: settled → confirm; proven-failed →
compensate; unknown → hold + `settlement_unknown` + manual review; mismatch → security
incident — correction 8), compensate, verify_outcome, remediate_outcome, reconcile`
with hand-rolled fakes; the deterministic
scorer lives HERE, not in graph nodes: **floor-reject below quality floor BEFORE any cost
comparison**, then `risk_adjusted_cost = purchase_price + observed_retry_probability ×
retry_price + deadline_miss_probability × sla_penalty + trial_to_production_drift`
(evidence classes: measured_production < measured_trial < provider_claim), every term
surfaced numerically with **coefficient provenance labels** (mandate | org policy |
historical verified outcomes | cold-start default) under a **versioned scoring policy**
(config file; version + hash recorded on the selection ledger event). Also
`decide_evidence_plan` — the deterministic pre-audition check (expected price improvement
vs audition cost vs evidence freshness vs deadline impact → run audition / reuse / skip),
displayed as beat 2. Audition set and verification holdout are disjoint fixtures.
**Exit:** use-case tests read as user stories; fake-driven; scorer term-by-term
assertions incl. floor-first ordering, drift adjustment, provenance labels, policy
version on the ledger event; `decide_evidence_plan` branch tests; 100%.

### Task 2.2: Alembic schema per design/02 **rev 4 — implement the consolidated DDL
verbatim** (procurement_tasks, pools+funding accounts, journals with the full deferred
validation trigger, providers/offers/evidence_plans/auditions/selection_decisions,
proposals + append-only policy_evaluations + approval_decisions, attempts/receipts/
credentials/rail_operations/reconciliation_cases, idempotency (scope,key) PK, events +
ledger_heads, agent registry + grant_reservations)
**Exit:** testcontainers migration up→down→up; **every row of the design/02 §6 invariant
matrix has a proving test against real PostgreSQL** (incl. empty-journal rejection,
line-mutation rejection, posting-matrix violations, cross-mission composite-FK
violations, funding-bounds, TRUNCATE revocation).

### Task 2.3: Repositories + SqlAlchemyUoW + outbox + serialized ledger append
**Exit:** UoW rollback; outbox row after commit; FOR UPDATE reservation contention test;
**concurrent-append test: parallel appends → gapless seq, unbroken hash chain** (review
A9/B12); EXPLAIN snapshots for hot queries checked in (review B15).

### Task 2.4: LISTEN/NOTIFY broadcaster + SSE endpoint (ledger-only feed)
NOTIFY is wake-up only; broadcaster also short-polls the ledger (missed-notification
recovery); SSE streams the per-event-type **public projection**, never raw payloads
(design/02 eventing semantics).
**Exit:** insert → SSE client receives; reconnect replays via `Last-Event-ID`; kill the
LISTEN connection mid-stream → events still arrive via poll; projection whitelist test
(a field outside the whitelist never appears in the stream); ledger rows carry trace_id
and the UI can deep-link.

### Task 2.5 (Tue): **Vertical slice checkpoint** — minimal API route + minimal UI page
drive: create mission (canned mandate) → one real x402 benchmark on testnet → ledger →
SSE renders event with explorer link. This is the Tue Aug 4 exit gate (review B2/B3).

## Phase 3 — Rails complete (Wed Aug 5)

### Task 3.1: Provider mocks (ExactFlow, BudgetFlow, LegacyBatch + injection payload)
All three process the SAME hidden audition set under the same rubric — x402 providers on
their paid production endpoints (`measured_production`), LegacyBatch via a free-trial
endpoint (`measured_trial`); raw sample outputs returned for UI display. The
payment-identifier dedup cache lives in shared Postgres, never process memory.
**Exit:** contract tests; x402ResourceServer with `payment-identifier` dedup (replay →
cached, mutate → 409); LegacyBatch checkout calls `MerchantAuthSimulatorPort`; audition
set ≠ verification holdout enforced by fixture layout.

### Task 3.2: x402 client adapter + facilitator ladder (all three rungs)
**Produces:** `X402Rail.pay(request, idempotency_key) -> Receipt` (never re-signs);
self-hosted `x402Facilitator` compose service with own funded signer (review B13);
settlement verified via RPC, tx hash + explorer URL persisted on the attempt (review B3).
**Exit:** respx unit tests; contract test per facilitator mode; live $0.01 settlement
smoke (not CI) with RPC verification.

### Task 3.3: Rain mock adapter (normative: research/01 §§4–5 in full)
**Produces:** `MockRainCardIssuer` + separate `MerchantAuthSimulatorPort` impl + HMAC
webhook signer/verifier (mock-only scheme) + `POST /webhooks/rain` with event-id dedup.
Idempotency keys mandatory on issue AND freeze/retire.
**Exit:** port contract suite (sandbox adapter must pass unchanged); decline-order table
tests; webhook signature + 5-min window + dedup-replay tests; sent-but-uncheckpointed
replay test (review B11).

## Phase 4 — LLM + graph + agents (Wed Aug 5 → Thu Aug 6)

### Task 4.1: LLM adapter + prompt store
**Produces:** `StructuredLLM.call(role, input, schema)` (strict json_schema, temp 0,
seed, fingerprint logging, refusal handling); `prompt_versions` DB store seeded from
in-repo files; Langfuse mirror with `langfuse_prompt` linking; master-prompt script.
**Exit:** fixture tests; refusal path; runtime resolves prompts by pinned version id only.

### Task 4.2: Eval harness — two tiers (review B8)
**Produces:** Tier-1 CI fixture suites; Tier-2 credentialed `make eval` job (bounded ≤25
calls/≤60 s) writing raw outputs + fingerprint + scores to `eval_report` and setting
`gated_at` only at 100% gates + determinism 5/5 (design/05 §4).
**Exit:** current prompts pass; a deliberately weakened prompt FAILS Tier 2; Langfuse
dataset-run mirror visible; Prometheus per-version series exist (review B9).

### Task 4.3: LangGraph mission graph (nodes = thin use-case callers)
**Topology per design/01 §6 rev 5**: evidence-plan node + fan-out over PLANNED auditions
(x402 AND trial paths), typed AuditionResult + quorum node, **atomic
`authorize_and_reserve` node** (no TOCTOU between policy check and reservation), purchase
SAGA subgraph (prepare_rail → execute → confirm, one checkpoint + idempotency record per
boundary), **branching `reconcile_rail_status`** (settled/proven-failed/unknown/mismatch
— unknown NEVER auto-compensates), escalation re-entering `authorize_and_reserve` with
typed validated approval payload, post-purchase failure → `remediate_outcome` (never
back into purchase), `record_injection_flag` → reachable `demo_attack_gate` (ledger
write before the gate), keyed/versioned MissionState, advisory-lock single-flight per
mission, `NodeTimeoutError` in retry_on.
**Exit:** routers parametrized; topology lock; path tests cover: happy (incl. beat-5
card-scope proof: wrong-merchant decline while active/unused → `merchant_not_allowed`,
valid auth, settle, retire, re-auth → `card_inactive`), validation reject,
escalate-approve (re-authorizes, does NOT bypass) / escalate-reject, **prompt-holds path
(flags only, NO proposal)**, **forced-compromise path ($5 → security BLOCK)**, **one
audition failure with quorum still selecting**, **all-auditions-failed → typed terminal
reconcile**, **saga crash between prepare_rail and confirm → resume settles exactly one
attempt**, **settlement-reconciliation triple (correction 8): remote-settled-after-
timeout → confirm_settlement runs FIRST (reserved→spent commit, then retire) + NO
release; still-unknown → reservation held + `settlement_unknown` + manual-review
terminal; mismatch → security incident, authority frozen**, **concurrent-grant race: two
missions against one org grant → exactly one reservation succeeds (proves atomic
authorize_and_reserve)**, **claim-then-act crash pair: kill after rail_operations claim
but before the external call → resume completes the SAME operation; kill after remote
success but before local commit → reconcile confirms, exactly one journal + one remote
effect**, **same idempotency key + different payload → rejected**, **payment-node
timeout produces NO automatic node retry (asserts the no-retry policy) and routes to
reconcile**, **webhook crash-safety: processed-status row reprocessed after simulated
crash; payload-hash mismatch flagged**, **verify-fail → remediate (asserts purchase saga
NOT re-entered)**;
replay-idempotency money test; security-effects test (zero rail calls post-compromise,
no card/signature, mission grant revoked, ledgered reasons); **single-flight test
(concurrent invoke on one mission_id → second is refused)**; **version-mismatch resume
fails loudly**; checkpoint-secret scan (review B10); fake-clock retry/timeout/
compensation tests + <180 s stopwatch (review B24).

### Task 4.4: Agent Registry use cases + bounded eval job
**Produces:** `create_agent`, `generate_prompt_version`, `activate_prompt_version`,
`freeze_agent`; background eval job with `evaluating` status + progress events + hard
budget + timeout→draft (review B16); pre-generated demo agent fixture.
**Exit:** meta-injection test (malicious description → boilerplate untouched); activation
blocked on any gate failure; measured create→activate time within budget.

## Phase 5 — API + UI complete (Thu Aug 6, freeze EOD)

### Task 5.1: Full REST API + OpenAPI → TS client
Missions (create/run/approve/reject), agents (CRUD/generate/activate/freeze), providers,
ledger, prompt versions + eval reports.
**Exit:** API tests; generated client compiles in frontend CI.

### Task 5.2: Mission control screen — evidence graph is the hero (design/01 §10 rev)
Animated evidence graph rendered from ledger events (same data as SSE timeline); red
compromised-proposal branch terminating at the policy gate; tournament table with numeric
penalty terms + inspectable raw samples; "Proof" drawer (Langfuse links, explorer links,
logs, journal, hash-verify); labeled compromise switch.
**Exit:** Vitest 100% authored-code thresholds; Playwright journeys: happy path incl.
explorer link, two-stage attack beat (flags-only, then forced BLOCK with rule-by-rule
rendering), SSE streaming; agent-creation modal with eval progress.

### Task 5.3: Cross-surface observability verification (bootstrap happened in 0.2)
**Exit:** one mission = one Langfuse trace (HTTP+SQL+LLM+policy spans); prompt-metrics
acceptance test (Langfuse API + Prometheus + UI link — review B9); log grep by payment_id
finds the trace.

## Phase 6 — Hardening only (Fri Aug 7 — nothing new after Thu freeze)

### Task 6.1: Deterministic demo driver + seeds + E2E reconciliation invariant
`make demo`: cold start <3 min; asserts every settled attempt resolves mission →
proposal → provider → attempt → benchmark/verification and journal totals equal ledger
totals (review B4).
### Task 6.2: Recorded backup video (real facilitator + real testnet).
### Task 6.2b: Bounded mutation-testing run (design/07 §5) on domain/policy, domain/budget,
domain/payment — time-boxed 2h; surviving mutants triaged as findings; never blocks 6.3.
### Task 6.3: Executable submission manifest — `make demo-verify` (review B25)
Seven rows = product-spec §5; each row: test command + UI proof + ledger query +
recording timestamp; fails if any row lacks evidence. Plus pitch assets per product-spec
§10 rev: the "buy evidence" one-liner, the Rain/x402 positioning sentences, the 85×
due-diligence ROI + $0.012/verified-ticket numbers, first-customer + metric slide, the
data-moat investor close, vision slide, Rewards mention, workshop question sheets.
**Exit:** `make demo-verify` green twice consecutively from cold start.

## Sequencing & parallelism

Critical path (dated table above): 0.1→0.2→1.x→2.1→2.2–2.5 (Tue slice!)→3.2→4.3→5.2→6.x.
Parallel-safe: 3.1/3.3 after 0.1; 4.1–4.2 after 1.4; 0.3 canaries independent. Rain
sandbox arrival any time = implement the Rain adapter against 3.3's contract suite PLUS
the live conformance pass in `docs/plan/00-readiness.md` (disabled-by-default live
tests); merchant simulator stays mock (design/01 §7). External readiness gate + env
inventory + webhook tunnel (cloudflared) live in `docs/plan/00-readiness.md`.

## Risk register (dated)

| Risk | Trigger | Mitigation |
|---|---|---|
| Faucet limits | funding late | Task 0.3 TONIGHT; spare funded buyer key |
| Facilitator flake | demo day | 3-rung ladder all contract-tested (3.2); backup video (6.2); daily canary + early $0.01 settlement |
| Rain sandbox never arrives | Fri | mock IS the demo (honest framing, design/04 Layer 7) |
| Langfuse RAM on demo laptop | compose up | Langfuse Cloud env flip (research/05 §a) |
| Coverage crunch | any evening | TDD with the code; gates live from Task 0.1 |
| Agent-eval latency in demo | live demo | bounded job + progress events + pre-gated demo agent (4.4) |
| Scope creep | any | stretch only after `make demo-verify` green |
