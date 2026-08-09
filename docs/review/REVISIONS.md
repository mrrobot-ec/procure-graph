# Review Dispositions

## Rain-integration honesty + readiness review, round 11 (2026-08-04)

Adopted: evidence-tier errata on research/01 (Observed / Official behavior /
Community-corroborated / Unresolved — community SDK shapes the mock, never the final
transport contract); `docs/plan/00-readiness.md` created (full env inventory incl. the
newly-surfaced PUBLIC WEBHOOK ENDPOINT gap + tunnel plan, 12-step minimum readiness
gate, 11-step Rain adapter conformance pass as disabled-by-default live tests, fixture
inventory); integration goal restated as "credentials + bounded adapter-conformance
pass", never "paste key and everything works". Rejected from the accompanying
sequencing advice: re-introduction of leases/fencing/SKIP LOCKED into the build — those
remain ADR-004 deferred per round 10; correctness architecture that IS in scope
(claim-then-act, idempotency, locks, reconciliation) was already in the build path.

## Multi-worker correctness review, round 10 (2026-08-04) — single-host fixes ADOPTED; fleet machinery stays ADR-004

Adopted into the build (correct even single-host):
1. **Claim-then-act protocol** replaces check-then-act everywhere: INSERT…ON CONFLICT
   claim on `rail_operations` (x402: exact signed payload + nonce persisted encrypted,
   status `prepared`) → commit → external call (never inside a transaction) → CAS
   finalize; ambiguity → reconcile, never guess.
2. **Idempotency keys from durable business IDs** (audition_id / payment_attempt_id /
   rail_operation_id), never `{mission}:{node}:{provider}` — node names and topology can
   no longer define financial identity.
3. **Payment-node retry contradiction fixed**: LLM/read nodes keep bounded retries;
   payment/credential nodes get explicit NO-retry policies (LangGraph retries
   NodeTimeoutError by default) — timeout = unknown → reconcile only.
4. **Topology bug**: reconcile's remote-SETTLED edge went straight to retire_credential,
   skipping the reserved→spent journal — now settled → confirm_settlement → retire.
5. **Transactional webhook inbox**: status/payload_hash/attempts on rain_webhook_events;
   business transition + processed-mark in one transaction; hash mismatch = incident;
   monotonic attempt states.
6. **API idempotency semantics**: fingerprint-conflict rejection, in-progress 409,
   failed-is-retryable, stored http_status.
7. **Global lock order** (mission → grant → proposal → accounts by UUID → attempt/
   credential/rail-op → ledger head) + lock/statement timeouts + whole-transaction
   40001/40P01 retry + never hold locks across external calls; approval
   first-terminal-decision partial unique; agent-row lock for prompt version allocation;
   mock dedup cache in shared Postgres; money metrics derived from journals only.
8. **Rain idempotency honestly unproven**: defensive protocol (persist op first,
   findable metadata, query-before-act, issuance_unknown + reconciliation case, never
   blind reissue) until the sandbox confirms.
Plan 4.3 gains the crash pair (kill after claim / kill after remote success),
same-key-different-payload, no-auto-retry, and webhook crash-safety tests.

Deferred (stays ADR-004 with triggers): mission_runs lease/heartbeat/fencing,
event_deliveries + DLQ, eval_jobs lease/fence, rail-operation leases, multi-replica
kill-test matrix, shared-wallet signing/nonce service. Adopted the reviewer's honest
claim verbatim into ADR-004: "financially safe single-host architecture with explicit
production multi-worker design."

## Database go/no-go review (2026-08-04) — Phase 2 blockers resolved; 02-database.md → rev 4 CONSOLIDATED

All 8 P0/important groups adopted:
1. **Single authoritative schema** — 02 rewritten as complete DDL (research demoted to
   evidence-only; brief and plan updated to say so).
2. **Missing tables for graph IDs + evidence chain** — added procurement_tasks,
   evidence_plans, provider_offers (price moved OFF providers onto versioned offers),
   auditions (renamed from benchmarks), selection_decisions (scoring policy version +
   term breakdown), payment_receipts, policy_evaluations, approval_decisions. Audition
   micro-payments now also flow through proposals (uniform: every payment has a
   proposal through the same gate).
3. **Funding-account model resolved explicitly** — accounts(mission_id, pool_id NULL,
   kind) with funding⇔no-pool CHECK, one funding account per mission, composite FKs; no
   polymorphic owner, no virtual pool.
4. **Journal validation completed** — journals+lines immutable (reversals only);
   deferred trigger enforces ≥2 lines (catches empty journals), balance, single
   currency, same-mission accounts, posting matrix per reason, non-negative balances,
   funding bounds, proposal_id presence rules; idempotency_key NOT NULL.
5. **Budget-figure semantics defined** — mandate budget = immutable ceiling; pool
   allocated_minor = declared ceiling validated against allocate journals; journal
   balances = actual state; identities in the invariant matrix.
6. **Grant concurrency made implementable** — max_total_minor envelope +
   grant_reservations; authorize_and_reserve locks the grant row; the two-missions race
   test is now schema-supported.
7. **rail_operations typed side-effect log** — UNIQUE(rail, op, key), request digest,
   status, external ref, redacted response, timestamps; idempotency_keys → (scope,key)
   PK with in_progress/completed/failed.
8. **reconciliation_cases** — settlement_unknown is assignable/retryable/resolvable,
   the case row deduplicates late resolution.
Plus: composite same-mission FKs throughout; credential vocabulary
active/locked/used/retired/expired with full-unique proposal_id (replacement
unsupported) + Rain mapper; hash = sha256 of a canonical envelope object, BYTEA(32),
TRUNCATE revoked; range checks; full FK-index inventory; nested pools fixed via
pool_key uniqueness (kind no longer unique); ER diagram, invariant matrix, state
vocabulary, and 7 transaction recipes added to 02. Stale docs fixed (01 tree by
capability, correction 4 text, spec authorize_and_reserve, brief 01..07, plan rev refs);
baseline git commit established.

## Code-standards review (2026-08-04) — agreed ~95%; 07-code-standards.md → rev 2

Adopted: the quality-metric epigraph (cohesion/explicitness/substitutability/verifiable
boundaries — NOT file count) + the one-sentence file test and anti-fragmentation rule;
**application layer reorganized by capability** (procurement/ payment/ verification/
agents/, command+result+handler cohesion, global dto.py eliminated); typed-results vs
exceptions rule; explicit Clock/IdGenerator/randomness providers; one abstraction level
per function; composition over inheritance; anti-corruption mappers named explicitly;
aggregate-oriented repositories with intent methods, no generic Repository[T], separate
query ports; deliberate __init__ exports; payment/credential.py entity; Hypothesis
property suites REQUIRED for Money/journal/transitions/hash-chain; pip-audit in CI;
mutation testing adopted BOUNDED (policy/budget/payment domain only, 2h time-box,
Friday, never blocks the freeze — Task 6.2b).

Not adopted: `aggregate.py` file naming (concept names win navigation — six identical
filenames across packages is worse); per-commit mutation testing (burns the freeze).
Everything else in the review already matched 07 rev 1 (consumer-driven ISP, contract
suites, import-linter DIP, no-utils rule, no boolean flags).

## Production-architecture review (2026-08-04) — 2 correctness fixes ADOPTED into the build; runtime roadmap captured as ADR-004

**Adopted into the build:**
1. **Atomic authorize+reserve** — `authorize_payment` + `reserve_budget` merged into one
   `authorize_and_reserve` use case in ONE UoW (ordered row locks → policy re-check →
   verdict → reservation journal → `reserved`), eliminating the TOCTOU window between
   graph checkpoints; DB locks never span nodes; escalation approval re-enters the same
   atomic use case. Topology rev 5; concurrent-grant race test added (plan 4.3).
2. **Unknown settlements never auto-compensate** — `reconcile_rail_status` now branches:
   remote-settled → confirm (commit journal, retire, verify); proven-failed → compensate;
   still-unknown → reservation HELD + `settlement_unknown` attempt state + manual review;
   amount/merchant mismatch → security incident, nothing auto-released. New persistent
   attempt states in design/02; settlement-reconciliation test triple in plan 4.3.

**Cheap wins adopted:** NOTIFY as wake-up only + poll-recovery + public SSE projection
whitelist (plan 2.4); canonical hash input spec + versioned event envelope with
causation_id (design/02); multi-stage non-root images (plan 0.1).

**Deferred with named triggers — ADR-004:** process-role separation (API replicas /
SKIP LOCKED mission workers with lease+fencing / outbox dispatcher with consumer inbox
and DLQ / eval pool), tenancy + OIDC/RBAC + real-identity approvals, KMS/HSM signing,
SSRF-safe egress, version-aware workflow deployment, HA Postgres/PITR/restore drills,
chaos/load/failover suites, full container hardening, and the Redpanda/gRPC adoption
triggers (complements behind the outbox / after a real service split — never splitting
policy+reservation+journal). Advisory-lock session-scope caveat recorded honestly.

## Graph-robustness review (2026-08-04) — 6 corrections; 5½ adopted, generality tails to roadmap

1. **Audition plan not executed by the graph** (trial evidence had no producing node) —
   ADOPTED: `decide_evidence_plan` node + fan-out over planned auditions with x402 and
   trial paths (design/01 §6 rev 4). Reuse/quick/full-RFP triage remains roadmap.
2. **Shared escalation node for pre-purchase approval and post-purchase failure** —
   ADOPTED: approval re-enters `authorize` with a typed validated payload; verify-fail
   routes to `remediate_outcome` (accept-degraded | reconcile-failed) and can never
   re-enter purchase. Refund/reselect remediation = roadmap.
3. **Purchase node too coarse** — ADOPTED: purchase saga subgraph (reserve → prepare_rail
   → execute → confirm), one checkpoint + idempotency record per external boundary;
   failed/unknown → reconcile_rail_status → compensate.
4. **Missing provider-failure / no-feasible-supplier paths** — ADOPTED in typed form:
   AuditionResult Success|Failure + assess_evidence_quorum (partial evidence can still
   select; all-failed / none-above-floor exit typed). Replan loop = roadmap.
5. **Compromise node unreachable** — ADOPTED: record_injection_flag (ledger write before
   the gate, interrupt-safe) → demo_attack_gate driven by mission input (or interrupt for
   live control); no update_state tricks.
6. **State/concurrency/versioning/timeouts** — ADOPTED: keyed versioned MissionState
   (IDs only, provider-keyed dicts, distinct proposal histories), advisory-lock
   single-flight per mission + idempotent command IDs, graph/schema version pinning with
   fail-loud resume, NodeTimeoutError in retry_on, unknown-outcome → query rail by
   idempotency key before retry.

Schedule impact: ~half a day absorbed into Phase 2/4 tasks; Thursday freeze holds.

## External product review round 2 (2026-08-04) — 4 inconsistencies + 2 groundings + 1 roadmap item; all adopted

1. **Stale PROJECT-BRIEF** — rewritten as a thin pointer document with an explicit
   authority order; volatile details (pools, payloads, beats) removed so it cannot drift
   again. Spec bumped to rev 3.
2. **Topology still showed old injection path** — design/01 §6 now has two verify
   outcomes (flagged → no proposal → reconcile) and the compromise switch as the sole
   malicious-proposal source, substituting a fixed schema-valid buyer output through the
   NORMAL propose/authorize use cases.
3. **`trial`/`sample` vocabulary clash** — canonicalized everywhere to
   `measured_production` / `measured_trial` / `provider_claim` (the reliability axis is
   production-endpoint observation, not payment).
4. **Retired-card decline impossible** (mock first-hit order returns `card_inactive`
   before the merchant check) — demo reordered: scope proof (wrong-merchant →
   `merchant_not_allowed`) happens while the card is active and unused, before the valid
   settlement; post-retirement re-auth shows `card_inactive` as lifecycle proof. Rain
   mock contract untouched.
5. **85× counterfactual grounded** — ExactFlow seeded as the org's incumbent/default
   provider; fallback phrasing ("audition cost 1.2% of the price spread") recorded.
6. **Scoring coefficients authoritative** — exact term formula with per-coefficient
   provenance labels + versioned scoring policy recorded on the selection ledger event.
7. **Adaptive evidence procurement** — bounded core version ships (deterministic
   `decide_evidence_plan` shown as beat 2); full reuse/quick-audition/full-RFP triage is
   the named roadmap differentiator (spec §6).

## External pitch/product review round 1 (2026-08-04) — 9 sections, 7 adopted, 2 narrative-only

Adopted with doc changes: sharper one-liner + problem statement ("agents buy evidence
before they buy services") and do-not-lead-with list (spec §1/§10); blind-audition
protocol — same hidden set for all providers, holdout separation, confidence penalty by
evidence class, floor-reject before cost (spec §4, plan 2.1/3.1); **two-stage attack** —
prompt flags first (resolving a real prompt-vs-demo inconsistency the review caught),
then labeled "simulate compromised model" switch forcing a **$5 within-budget** proposal
through the real gate, plus wrong-merchant decline of the issued card (spec §4 beat 5,
guardrails Layer 1 canonical cases, plan 1.4/4.3/5.2); economics quantification (85×
due-diligence ROI, $0.012/verified ticket — spec final screen); first-customer +
primary-metric definition and data-moat investor close (spec §10); evidence graph as
hero UI with Proof drawer (design/01 §10, plan 5.2); Monad stretch re-ranked — signed
receipts first, ERC-8004 reputation flywheel second, workshop-gated (spec §6).

Narrative-only (no build change): "make Rain indispensable" — every listed mechanism was
already in the spec; adopted only the positioning sentence. "Data moat" — schema already
captures the data; it's a closing slide. Not adopted: Rain Rewards as a built feature
(API surface unknown — remains a mention), any promise of a real Rain decline without
sandbox support (honesty rule unchanged).

## Codex reviews (2026-08-03)

Two codex reviewers produced 53 findings (`codex-a.md` technical consistency ×28,
`codex-b.md` completeness/feasibility ×25). **All findings accepted** — none rejected.
Design docs revised to rev 2. Key resolutions:

## Money/units & demo math
- Compiled mandate now integer minor units + basis points (A1, A2); canonical lowercase
  states (A7); mission_id ≡ mandate UUID everywhere (A18).
- Pools rebalanced to $1/$18/$1 so ExactFlow ($18) is a valid next offer and the $6.00
  difference claim holds (A3). Evidence classes (`paid_benchmark`/`sample`/`claim`)
  recorded per quality input (A4).

## Architecture & flow
- `propose_payment` node added; post-settlement injection creates a FRESH proposal (A5).
- Role→node wiring table added; narrator is out-of-graph (A6).
- SSE is ledger-only; graph events persist transactionally before publication (A8).
- Ledger appends serialized via locked `ledger_heads` + concurrent-append tests (A9, B12).
- Rain mock contract: research/01 §§4–5 normative in full; HMAC labeled mock-only;
  one-file-swap claim scoped to issuer ops; `MerchantAuthSimulatorPort` separate seam
  (A10–A12, B23).
- Master prompt generates ROLE/CONTEXT/INSTRUCTIONS/EXAMPLES; code injects the rest —
  single schema everywhere (A13).

## Database
- Funding account + journal-leg table per reason (A15); pool `parent_id` nesting (A14,
  B17); `payment_proposals.version` (A16); explicit FK indexes (A17); events FKs +
  payment_id ≡ proposal id (A19); prompt immutability trigger + same-agent composite FK
  (A20); grant precedence + partial-unique active grants + mission-scoped freeze (A21);
  providers/benchmarks/outcome_verifications for referential reconciliation (B4);
  bounded ops bar: migration up/down CI, EXPLAIN snapshots, backup/restore scripts,
  pool sizing (B15).

## Gates & evals
- Unified activation thresholds: ALL hard gates at 100%, determinism 5/5; extraction
  accuracy trending-only (A22, B7).
- pytest/`make eval` is the sole gate authority (sets `gated_at`); Langfuse mirrors (A23).
- Runtime executes exact pinned prompt version ids; DB canonical; labels = metadata (A24).
- Two eval tiers: CI fixtures vs credentialed candidate-eval job on live gpt-4o-mini (B8).
- Prompt-metrics acceptance test added (B9).

## Policy semantics
- Rule algebra: pass|fail(reason, severity); security_block vs validation_reject —
  validation failures never freeze (A25, A26, B21).
- `OutsideMandateScope` is deterministic category/selection checks, no semantic claims (A25).
- ADR-003 rev 2: AgentDefinition holds NO spend authority; grants only (A27, B18).
- Agent evaluation = bounded background job with budget + demo fallback (B16).

## Coverage & security tests
- 100% branch on ALL authored code, frontend included; exclusions enumerated (A28, B6).
- Security-effects graph test (no rail calls/card/signature; grant revoked; card
  canceled) (B5); checkpoint-secret blob scan (B10); Rain idempotency mandatory +
  webhook dedup (B11); import-linter architecture gates (B19); lockfile + CVE audit (B20).

## Plan
- New application-layer task 2.1; graph nodes thin callers (B1).
- Dated critical path: vertical slice Tue, feature freeze Thu, Friday hardening only (B2).
- On-chain evidence: RPC-verified settlement + persisted tx hash + explorer link +
  Playwright assert (B3).
- Telemetry bootstrap moved to Phase 0 (B14); facilitator ladder fully built &
  contract-tested incl. self-hosted signer (B13); spare funded key + early $0.01
  settlement (B22); fake-clock retry/compensation + <180 s stopwatch (B24); executable
  `make demo-verify` submission manifest (B25).
