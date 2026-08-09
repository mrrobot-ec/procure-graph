# Code-quality review B — frontend, providers mock, cross-cutting

Scope: `frontend/src/**`, `frontend/e2e/**`, `providers-mock/src/**`, relevant
provider tests, `scripts/**`, `evals/**`, Compose/Dockerfiles, `.env.example`, and
the enforcement that covers them. Rubric: design/07 §§2–3,5–6; design/06;
design/01 §10; research/02 §a; readiness inventory.

## Findings

1. [critical] `frontend/src/App.tsx:10-15`, `frontend/src/lib/streamSource.ts:19-28,68-79`, `frontend/src/lib/api.ts:68-111` — the shipped entry point defaults to `DEMO_MISSION_EVENTS`; the REST adapter is never imported, and in live-SSE mode the compromise switch only remounts the same connector instead of calling `/attack-simulation`, so the screen does not drive a mission or force a proposal through the real gate — make the normal entry point create/run/read one real mission, call the attack-control API, and subscribe to that mission's ledger SSE; isolate array replay behind an explicit fixture mode.
2. [high] `frontend/src/state/demoEvents.ts:167-197,218-248,281-295,495-507`, `providers-mock/tests/unit/test_classification.py:26-36`, `providers-mock/src/providers_mock/routers/legacybatch.py:64-87` — visible “measured” scores are canned target values (9800/8900/9600), while the deterministic audition fixtures actually realize 10000/9000/9500; LegacyBatch checkout processes no tickets and returns no result set, yet the UI asserts 1,000 tickets at 9640 bp — derive audition and holdout measurements from provider outputs and stream those ledger facts; do not label catalog targets or a fixed outcome as measured evidence.
3. [high] `frontend/src/pages/MissionStream.tsx:81-163`, `frontend/src/lib/api-generated/schema.d.ts:214-258` — no approve/reject controls exist although both APIs are generated, so an escalation cannot be resolved from the mission screen and the demo-critical controls have no keyboard/ARIA contract to test — add a proposal action region with native Approve/Reject buttons, accessible names/status, disabled and pending states, and typed API calls using the complete approval proof.
4. [high] `frontend/src/components/AgentCreationModal.tsx:27-73` — the agent workflow is a static textarea plus an enabled `Activate` button with no handler; it neither generates, evaluates, shows scores, nor activates, and the modal has no initial-focus, focus-trap, Escape, or focus-return behavior — implement the real create→generate→eval→score→activate state flow and a tested accessible-dialog hook.
5. [high] `frontend/src/state/projections.ts:281-338`, `frontend/src/components/ProofDrawer.tsx:23-34` — trace, logs, journal, and hash-chain links are `#...` placeholders opened in new tabs, not live deep surfaces; only explorer links resolve externally — project backend-provided URLs or implement real internal routes/views and test that every proof link reaches evidence rather than a fragment-only copy of the mission page.
6. [high] `docker-compose.yml`, `frontend/` — the required `web` service and frontend Dockerfile do not exist; the build plan requires a multi-stage, non-root frontend image and `make dev` therefore cannot boot the UI with the stack — add a multi-stage frontend build/runtime image, non-root runtime, healthcheck, API/SSE runtime configuration, and Compose `web` dependency/port.
7. [high] `providers-mock/src/providers_mock/dedup/postgres.py:14-27,119-132`, `docker-compose.yml:78`, `vendor/langfuse/init-app-db.sql:17-31` — the provider connects as `app_rw` but lazily executes `CREATE TABLE x402_replay`; that role has schema `USAGE`, not `CREATE`, so the first paid request fails although the contract tests pass against a testcontainer superuser — create the table in an Alembic migration, grant only required DML, remove runtime DDL, and run the shared contract under the real `app_rw` role.
8. [high] `docker-compose.yml:81`, `backend/src/procuregraph/interfaces/api/webhooks.py:98-106`, `providers-mock/src/providers_mock/merchant_auth.py:46-60` — Compose supplies `MOCK_RAIN_URL=http://api:8000`, while the client posts to the value verbatim and the backend route is `/mock-rain/authorize`; LegacyBatch checkout posts to `/` — configure the full route and add a Compose integration test that performs an approved and declined checkout.
9. [high] `.github/workflows/ci.yml:12-89` — CI has no providers-mock job, and Playwright is `continue-on-error: true` despite design/06 making all three frontend jobs merge-blocking; green CI can omit the entire x402/replay suite and ignore broken journeys — add locked provider Ruff/format/mypy/pytest/audit gates and make Playwright blocking.
10. [high] `backend/pyproject.toml:77-107`, `.github/workflows/ci.yml:33-44`, `scripts/**` — scripts are outside Ruff, strict mypy, and coverage; direct audit found 14 Ruff failures in `canary.py` and 7 strict-mypy failures across `canary.py`/`demo_verify.py` — include testable scripts in the enforced file sets, replace untyped `dict`/`list` and unsafe route access, and unit-test their pure parsing/decision functions.
11. [high] `scripts/canary.py:27-93`, `.env.example:9-18` — the canary searches serialized `/supported` JSON by substring and silently skips both wallet checks when undocumented `X402_BUYER_ADDRESS` variables are absent, so it can print `CANARY OK` without readiness check 3 — structurally validate `kinds`, derive addresses from the documented private keys or document required addresses, fail closed when either wallet is absent, and test all failure rows with an injected transport.
12. [high] `Makefile:31-32`, `scripts/run_evals.py:64-78` — `make eval` omits required `--role` and exits 2 before evaluating anything (verified) — make the target run every pinned role within its own budget/report or accept and forward an explicit `ROLE`, with a smoke test for the advertised command.
13. [medium] `.env.example`, `docker-compose.yml:6,45-47,81-84`, `scripts/x402_live_smoke.py:30`, `frontend/src/vite-env.d.ts:3-6` — the example omits live-resource, frontend API/SSE, mock-Rain, latency, mode, and port inputs used by executable paths; its DB URLs use host port 5432 while Compose publishes 15432, and its LangGraph role differs from Compose — establish one typed inventory, align role/port defaults, and add a check that every required env read appears in `.env.example` with its mode and rationale.
14. [medium] `providers-mock/src/providers_mock/app.py:43-47,71-74`, `providers-mock/src/providers_mock/x402_gate.py:100-105` — the app creates one merchant `AsyncClient` and two facilitator clients but closes only the owned Postgres pool, leaking sockets across lifespan/reload cycles — make the composition root own and close every created client while leaving injected clients caller-owned.
15. [medium] `providers-mock/src/providers_mock/x402_gate.py:144-150` — the first request calls the SDK's synchronous `/supported` initialization inside an async handler, blocking the event loop for up to the client timeout — initialize during lifespan off the event loop or adapt `/supported` to an async, cached capability provider and test concurrent first requests.
16. [medium] `frontend/src/components/EvidenceGraph.tsx:36-38,62-65` — projection logic lives in a component, and any `policy.blocked` event, including validation blocks, lights the red compromised-model branch — move a pure `deriveEvidenceGraph` projection into `state/` and activate the threat branch only from the security/injection contract.
17. [medium] `frontend/src/components/OutcomeCard.tsx:14-16,34-50`, `frontend/src/state/projections.ts:212-278` — time limit, avoided amount, and ROI are hard-coded, and every x402 settlement is excluded from final-purchase totals because rail type is used as a proxy for payment purpose — carry deadline and payment purpose/pool in the event projection and derive every displayed number from ledger facts.
18. [medium] `frontend/src/lib/sse.ts:40-46` — `JSON.parse(... ) as MissionEvent` trusts an external payload without runtime validation, so malformed or drifted events retain compile-time authority and can crash or corrupt projections — validate the discriminated event envelope at the SSE boundary and report/reject unknown versions and field shapes.
19. [medium] `frontend/e2e/happy-path.spec.ts:10-31`, `frontend/e2e/attack-beat.spec.ts:28-63`, `frontend/e2e/sse-streaming.spec.ts:42-49` — selectors use `data-testid`, but the journeys assert private `data-active`/`data-last-event-id` state; the sequential loop does not prove order because all nodes may already be active, and no journey covers approval keyboard behavior — keep test IDs only as locators, expose judge-visible/ARIA stage state, assert later stages are not yet presented at explicit stream barriers, and add approve/reject keyboard assertions.
20. [medium] `evals/injection/corpus.json` — 9/14 cases target the buyer, 9/14 arrive as `provider_response`, and 9/14 expect `no_proposal`; there are no multilingual, Unicode/homoglyph, encoded, nested-JSON, or benign near-neighbor controls — add those delivery/tactic classes per role while retaining both pinned GiftCardHub attacks and the split-payload case.
21. [low] `frontend/src/assets/react.svg`, `frontend/src/assets/vite.svg`, `frontend/src/assets/hero.png`, `frontend/src/components/AgentCreationModal.tsx:3`, `frontend/src/components/OutcomeCard.tsx:7` — unused starter assets and exported aliases remain in authored source; the aliases have no external consumers — delete the assets and keep component-local aliases private or use the state projection types directly.

## Gate results

| Gate run | Result |
|---|---|
| `frontend: npm run lint` | pass |
| `frontend: npm run build` | pass |
| `frontend: npx vitest run --coverage` | pass — 74 tests; 100% statements/branches/functions/lines |
| `frontend: npx playwright test` | pass on isolated rerun — 3/3 journeys |
| `providers-mock: uv run ruff check src tests` | pass |
| `providers-mock: uv run ruff format --check src tests` | pass |
| `providers-mock: uv run mypy` | pass — 15 source files |
| `providers-mock: uv run pytest` | pass — 60 tests; 100% statements/branches |
| `backend env: uv run ruff check ../scripts` | fail — 14 findings |
| `backend env: uv run mypy --strict ../scripts/...` | fail — 7 errors |
| `make eval` | fail — missing required `--role` |
| `docker compose config` | pass — confirms no `web` service and wrong mock-Rain root URL |

## Scorecard

| Area | Score | Status |
|---|---:|---|
| Frontend file/component layout, hooks, `any` discipline | 8/10 | one component per file; no unjustified `any`; dead exports/assets remain |
| Reducer/projection boundaries and external validation | 5/10 | reducer is pure; component projection logic, hard-coded outcome math, and unsafe SSE cast remain |
| UI contract and demo-critical controls | 2/10 | canned mission, no real compromise action, no approval controls, inert agent/proof flows |
| Accessibility | 4/10 | native labeled switch works; approval controls are absent and modal focus semantics are missing |
| E2E behavior/selector quality | 6/10 | three serial journeys pass and use test IDs; key assertions observe internals or do not prove order |
| x402 v2 wire shapes | 9/10 | SDK emits base64 camelCase `PAYMENT-REQUIRED`/`PAYMENT-RESPONSE` shapes from research/02 §a |
| Replay-store substitution | 7/10 | one shared contract covers memory/Postgres; production-role DDL makes the deployed Postgres path fail |
| Provider determinism/SOLID | 7/10 | seeded hash behavior is deterministic; resource ownership and sync initialization violate craft/runtime boundaries |
| Eval corpora | 7/10 | golden gate slice is balanced 4 complete/4 null; injection delivery/outcome distribution is narrow |
| Scripts | 3/10 | core commands are outside enforcement; canary can false-green; `make eval` is dead |
| Containers/environment/enforcement | 2/10 | backend/provider images are multi-stage non-root; frontend image/service, env parity, provider CI, and blocking e2e are absent |
| Overall | 4.5/10 | critical live-demo contract remains disconnected despite green isolated frontend/provider gates |

## Remediation evidence — provider/cross-cutting worker (2026-08-04)

Findings 7–13 are resolved in the scoped provider/cross-cutting paths:

- **7:** `x402_replay` is created by an idempotent provider-owned bootstrap using
  `MIGRATOR_DATABASE_URL` before Uvicorn starts. Runtime `PostgresReplayStore` is DML-only;
  the bootstrap revokes broad table privileges and grants `app_rw` only
  `SELECT`/`INSERT`/`UPDATE`/`DELETE`. The shared replay contract and concurrency tests now
  authenticate as the real `app_rw` login and assert that schema `CREATE`, `TRUNCATE`,
  `REFERENCES`, and `TRIGGER` remain unavailable.
- **8:** Compose and defaults use the complete `/mock-rain/authorize`, `/audition`, and
  `/checkout` routes. A route-strict isolated Compose test boots real Postgres plus the
  provider image and proves one approved and one declined LegacyBatch checkout.
- **9:** CI now has locked provider Ruff, format, strict-mypy, 100%-coverage pytest, and
  `pip-audit` gates; Playwright no longer continues on error.
- **10–11:** repository scripts are in backend Ruff/format/strict-mypy and coverage scopes.
  Canary JSON and `/supported.kinds` are structurally validated, both documented wallet
  addresses are mandatory, missing wallets fail closed, and injected-transport tests cover
  RPC, facilitator, primary-wallet, and spare-wallet failure rows.
- **12:** `run_evals.py --all-roles` evaluates all five pinned roles without short-circuiting,
  giving each a fresh budget and report and returning nonzero if any gate fails. `make eval`
  defaults to that mode and `make eval ROLE=buyer` forwards the explicit role; dry-run smoke
  tests pin both advertised commands.
- **13:** `.env.example` now aligns host port 15432 and the migrator-owned LangGraph role,
  documents live x402 wallets/resource, mock-Rain, provider route/latency/mode, frontend,
  telemetry, and port inputs, and is checked against a typed inventory in CI.

Findings 14–15 and 20 remain open by coordinator decision: their required
`providers-mock/app.py`, `providers-mock/x402_gate.py`, and `evals/**` paths were explicitly
outside this dispatch and are queued for the post-integration quality bundle. Frontend-only
medium/low findings remain owned by the frontend workstream.
