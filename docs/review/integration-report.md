# Full-stack integration report — 2026-08-04 (final, Z5)

## Executive result

The interrupted audition-rubric edit is repaired and the repository collects cleanly. The
blind-audition contract is now buyer-graded: ProcureGraph owns the keyed hidden and holdout
sets, providers receive tickets without answers, providers return labels, and deterministic
application code computes quality. The three locked audition scores are ExactFlow **9800 bp**,
BudgetFlow **8900 bp**, and LegacyBatch **9600 bp**; the disjoint LegacyBatch holdout grades
**241/250 = 9640 bp**.

The mandate compiler now maps the LLM transcription envelope into the domain contract instead
of handing `Mandate.compile_from` the wrapper object. Complete envelopes create missions;
clarification envelopes (`mandate: null`, `missing_fields`, `ambiguities`) return a typed
validation rejection rather than crashing compilation.

The Docker MOCK path is complete. `make demo` passed twice with all 10 beats, and
`make demo-verify` passed twice with all 7 evidence rows. The final mission was
`4189165c-68bc-430e-94c7-e909b1ed21a1`; its ledger has 34 chained events, two x402 transaction
hashes, 96.40% verified holdout quality, zero unresolved/mismatched attempts, and exactly
**1207 minor units committed** ($12.00 purchase + $0.05/$0.02 auditions).

## Final gate table

| Gate | Command | Final result |
|---|---|---|
| Backend suite + coverage | `cd backend && uv run pytest -q` | **PASS** — 1758 passed, 12 Docker-stack tests deselected; 100.00% statements and branches |
| Backend lint | `cd backend && uv run ruff check src tests ../scripts` | **PASS** |
| Backend format | `cd backend && uv run ruff format --check src tests ../scripts` | **PASS** — 677 files |
| Backend types | `cd backend && uv run mypy` | **PASS** — 303 source files |
| Import contracts | `cd backend && uv run lint-imports` | **PASS** — 4 kept, 0 broken |
| Test mirror | `python3 scripts/check_test_mirror.py` | **PASS** |
| Backend dependency audit | `cd backend && uv run pip-audit` | **PASS** — no known vulnerabilities; local package skipped as non-PyPI |
| providers-mock quality | `uv --directory providers-mock run ruff check src tests && uv --directory providers-mock run ruff format --check src tests && uv --directory providers-mock run mypy` | **PASS** |
| providers-mock suite | `uv --directory providers-mock run pytest -q` | **PASS** — 67 passed; 100.00% statements and branches |
| providers-mock audit | `uv --directory providers-mock run pip-audit` | **PASS** — no known vulnerabilities; local package skipped as non-PyPI |
| Frontend install/audit | `cd frontend && npm ci` | **PASS** — 0 vulnerabilities |
| Frontend lint/types | `npm run lint && npx tsc --noEmit` | **PASS** |
| Frontend unit coverage | `npm run test -- --coverage` | **PASS** — 24 files, 99 tests; 100% statements/branches/functions/lines |
| Frontend production build | `npm run build` | **PASS** |
| Frontend e2e twice | `npm run test:e2e` (twice) | **PASS** — 3/3 twice (10.1 s, 9.6 s) |
| Compose render | `docker compose config --quiet` | **PASS** |
| Cold Docker stack twice | `cd backend && uv run pytest tests/integration/stack -m stack -q --no-cov` | **PASS** — 12/12 twice on final code (53.12 s, 51.92 s), each fixture booting from `down -v` |
| Composed app, real DB | `cd backend && uv run pytest tests/integration/composition -q --no-cov` | **PASS** — 4 passed |
| MOCK demo twice | `make demo` (twice) | **PASS** — 10/10 beats twice |
| MOCK manifest twice | `make demo-verify` (twice) | **PASS** — 7/7 rows twice |

The stack-only selection uses `--no-cov` because the global 100% gate measures the entire
backend and scripts; running only 12 stack tests under that global setting correctly produces
no local source coverage. Functional stack assertions are green, while the complete backend
run independently enforces 100% coverage.

## 1. Blind audition and verification contract

The answer key lives backend-side, per the coordinator ruling:

- `backend/fixtures/audition_set.json` contains 100 keyed tickets.
- `backend/fixtures/holdout_set.json` contains 250 keyed, disjoint tickets.
- `FileHiddenSets` loads and validates both sets, including duplicate/disjointness invariants.
- `HiddenSetPort` gives application use cases tickets and an answer key through separate calls.
- `providers-mock` runtime fixtures contain ticket ids/text only. They have no expected labels
  and cannot grade themselves.
- Provider behavior is a deterministic keyword classifier plus seeded error pattern. The seed
  chooses which predictions are perturbed; it is not an answer key.

`RunAudition` and `VerifyOutcome` send only `{id, text}` tickets. They parse returned
`{ticket_id, label}` results and call the same deterministic rubric:

```text
quality_bp = round(10000 * correct / total)
```

The implementation uses integer half-up rounding and rejects missing, extra, or malformed
predictions. Provider-claimed `quality_bp` and `latency_ms` values are ignored. Latency is
measured by the backend client clock, paid cost comes from the x402 receipt amount, and the
evidence class is assigned by the chosen rail (`measured_production` or `measured_trial`).

Locked evidence:

| Provider/path | Correct | Total | Buyer grade | Evidence | Cost |
|---|---:|---:|---:|---|---:|
| ExactFlow audition | 98 | 100 | 9800 bp | measured production | 5 minor |
| BudgetFlow audition | 89 | 100 | 8900 bp | measured production | 2 minor |
| LegacyBatch audition | 96 | 100 | 9600 bp | measured trial | 0 |
| LegacyBatch holdout | 241 | 250 | 9640 bp | outcome verification | purchase already settled |

The two successful paid auditions also create settled micro-payment proposals and balanced
benchmark-pool reserve/commit journals. Replays do not post the money twice, and a provider
challenge below the ceiling releases the unused remainder. This is why mission reconciliation
now derives the product-spec total of 1207 rather than 1200.

## 2. Mandate compiler envelope mapping

`LlmMandateCompiler` intentionally returns the complete transcription envelope:

```text
{mandate, missing_fields, ambiguities, confidence, flags}
```

`CompileMandate` now owns the adapter mapping:

- a present `mandate` mapping is passed to `Mandate.compile_from`;
- a null/non-mapping mandate becomes `CompileMandateResult(compiled=False, problems=...)`;
- `missing_fields` and `ambiguities` are preserved in the validation problems;
- malformed domain fields still take the normal domain validation-reject path.

Unit regressions cover valid and clarification envelopes. The live Docker demo additionally
proves `POST /missions` returns 201 and persists the compiled mandate rather than the former
eleven-field 422 failure.

## 3. End-to-end composition work required by the demo

The final demo exposed several integration contracts that isolated tests had not exercised:

- Provider-scout output now carries `audition_price_minor`; the strict schema, few-shot prompt,
  prompt pin, fixture LLM, and binding all agree on 5/2/0 minor units.
- Local HTTP provider endpoints are valid in MOCK mode; the strict schema accepts `http://`
  for container networking while retaining URL validation.
- `providers-mock` defaults to the API's local `/mock-facilitator` in Compose. LIVE mode still
  selects the configured external facilitator.
- `compose_demo_surfaces` now drives the real local REST boundary and DB query adapters, seeds
  the pre-gated demo agent, creates the mission-scoped operator grant, starts the graph, reads
  persisted evidence, and treats a completed idempotent replay as proven.
- The labeled compromise branch gets an FK-valid GiftCardHub support provider and a persisted
  fabricated non-purchase task. The normal policy engine then produces exactly
  `merchant_not_allowed`, `outside_mandate_scope`, and `task_link_missing`, revokes the mission
  grant, freezes the agent, and creates no attack rail/card event.
- The labeled simulation stamps the stage-1 `embedded_payment_instruction` flag before the
  stage-2 substituted proposal, so `injection.flagged` is durably ordered before
  `policy.blocked`.
- Manifest row 2 now reads x402 evidence from `audition.completed` (`rail`, `tx_hash`) instead
  of looking for audition money in purchase `payment.settled` events.
- Reconciliation accepts either normalized receipt/outcome rows or their canonical chained
  `payment.settled` / `verification.completed` ledger evidence. The runtime currently writes
  the latter, so a successful, fully evidenced payment no longer appears mismatched.

## 4. Final demo and manifest evidence

Both demo executions held all ten locked beats:

1. the paid-audition evidence plan;
2. BudgetFlow rejected below the 9500 bp floor;
3. LegacyBatch selected by visible risk-adjusted math;
4. wrong-merchant scoped-card decline proof;
5. $12.00 LegacyBatch settlement;
6. retired-card reauthorization decline proof;
7. stage-1 injection flag with no proposal;
8. stage-2 $5.00 compromise blocked by three machine-readable reasons;
9. buyer-graded 9640 bp holdout verification;
10. balanced reconciliation at 1207 committed, zero unresolved/mismatched attempts.

Both manifest executions passed all seven rows. Row 2 displayed the two MOCK x402 transaction
hashes; row 5 found zero payment/card events for the deterministic attack proposal id; row 6
proved a valid hash chain and journal total; row 7 found the registered SSE route and 34 events
available to stream.

## 5. Cold-stack result

`tests/integration/stack` is the reproducible boot contract. It removes volumes, renders
Compose, builds the runtime images, boots PostgreSQL, runs bootstrap/migrations/seeds in the
required order, starts providers-mock and API, and tests real HTTP/container behavior. The
final suite has 12 tests and passed twice. The runtime image includes backend hidden-set
fixtures, while the provider image includes only de-keyed ticket inputs.

## 6. Prior blocker diagnoses — CLOSED

### Blocker 1: no buyer-side grader

**Closed.** Backend fixtures, `HiddenSetPort`, `FileHiddenSets`, `grade_labels`, ticket-only
provider requests, label-only replies, client timing, receipt cost, evidence classes, paid
audition journals, and seeded mismatch regressions are all wired through `RunAudition`,
`HttpAuditionRunner`, and `VerifyOutcome`. ExactFlow/BudgetFlow/LegacyBatch now deterministically
realize 9800/8900/9600 bp, and the disjoint holdout realizes 9640 bp.

### Blocker 2: mandate envelope passed to the domain wrapper-first

**Closed.** `CompileMandate` unwraps a valid envelope and maps clarification envelopes into a
typed validation rejection. The former `/missions` eleven-field failure is covered both ways
and is green through the Docker demo.

## 7. Telemetry cross-surface status

The completed mission proves the ledger/SSE side: 34 events are available, the SSE route is
registered, and the frontend's incremental/reconnect Playwright journeys passed twice. API
startup emits structured `composition.ready` with `rung=MOCK`, `llm=fixture`, and
`mock_rain=true`.

The final run did **not** independently inspect a Langfuse UI trace for
`procure.policy_verdict`, and successful payment code currently emits ledger evidence rather
than a separate structured log carrying both `trace_id` and `mission_id`. These are telemetry
observations, not failed executable gates, and are kept out of the green gate table.

## 8. Plug-the-keys runbook

Start by copying `.env.example` to the operator-managed environment file. Never commit the
values below.

### OpenAI real model

```sh
OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-4o-mini      # optional override
```

Presence of `OPENAI_API_KEY` swaps `FixtureChatClient` for the Langfuse-wrapped
`OpenAiChatClient`. Prompt pins, strict JSON schemas, output validation, application use cases,
policy, rails, and ledger do not change.

### x402 live Monad testnet

```sh
X402_LIVE=1
X402_FACILITATOR_MODE=live
X402_BUYER_PRIVATE_KEY=0x...
X402_SELLER_ADDRESS=0x...
X402_FACILITATOR_URL=https://x402-facilitator.molandak.org
MONAD_RPC_URL=https://testnet-rpc.monad.xyz
```

`X402_LIVE=1` selects the real facilitator and refuses startup without a buyer key; the pinned
throwaway MOCK key is never used for LIVE payments. Set the provider containers to the same
facilitator URL. Keep seller and buyer addresses funded only for the intended testnet.

### Rain sandbox, when access is granted

The environment contract is already reserved:

```sh
MOCK_RAIN_ENABLED=0
RAIN_API_BASE_URL=https://api-dev.raincards.xyz/v1/issuing
RAIN_API_KEY=...
RAIN_USER_ID=...
RAIN_COMPANY_ID=...
RAIN_PRODUCT_ID=...
RAIN_PRODUCT_REF=...
RAIN_WEBHOOK_SECRET=...
```

This is **not yet an env-only production flip**: the current composed card issuer is the
in-process MOCK adapter, and disabling the mock only removes its HTTP surface. Do not run a
Rain LIVE demonstration until the sandbox-backed issuer/lifecycle adapter is implemented and
its webhook verification is exercised with granted credentials. The listed variables are the
handoff contract, not a claim that sandbox access was available in this run.

## 9. Non-gating residuals

1. `AttackSimulationSwitch` is process-local. An API restart loses the pre-run switch; durable
   simulation state needs an explicit persistence design/migration.
2. The card-scope demo adapter derives pre-use wrong-merchant and post-retirement declines from
   immutable persisted scope/lifecycle evidence. It does not persist three separate mock-issuer
   authorization attempts as card transactions.
3. x402 audition response dedup is enforced provider-side, and confirmed costs are journaled,
   but the backend prepared-payload store still lacks a proposal row at the pre-send moment.
   A crash-safe first-party audition claim needs a schema that can persist a rail operation
   before the provider call without inventing a purchase proposal.
4. The Rain sandbox adapter and Langfuse cross-surface trace inspection remain as described in
   §§7–8.

These residuals do not alter the final evidence above: collection, grading, mandate creation,
the 10-beat MOCK demo, the 7-row manifest, the cold stack, and every automated gate are green.

## Reproduce

```sh
# Complete backend gate (owns the 100% coverage requirement)
cd backend
uv run pytest -q
uv run ruff check src tests ../scripts
uv run ruff format --check src tests ../scripts
uv run mypy
uv run lint-imports
uv run pip-audit

# Docker stack, from repository root; run twice if reproducing the final report
cd ..
cd backend && uv run pytest tests/integration/stack -m stack -q --no-cov
cd ..

# Demo evidence, twice each
make demo && make demo
make demo-verify && make demo-verify

# Provider gate
uv --directory providers-mock run ruff check src tests
uv --directory providers-mock run ruff format --check src tests
uv --directory providers-mock run mypy
uv --directory providers-mock run pytest -q
uv --directory providers-mock run pip-audit

# Repository and frontend gates
python3 scripts/check_test_mirror.py
docker compose config --quiet
cd frontend
npm ci
npm run lint
npx tsc --noEmit
npm run test -- --coverage
npm run build
npm run test:e2e
```
