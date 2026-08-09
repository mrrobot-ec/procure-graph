# ProcureGraph final verification report

Verified 2026-08-05 01:36 EDT from a clean Docker volume. This is the definitive
post-repair record for the repository state handed off by the final verification
worker.

## Executive result

All required executable gates are green. The composed web application drove the
real API, mission graph, PostgreSQL ledger, provider HTTP service, and SSE route
end to end in Playwright live mode. The external LLM, Rain, and x402 venues were
intentionally MOCK because no real credentials or funded testnet venue were
available; that boundary is called out below and is not represented as a live
external settlement.

The final cold volume produced:

- Playwright live mode: **3/3** journeys green.
- Deterministic demo: **10/10** beats green.
- Demo verification: **7/7** evidence rows green.
- Backend: **2,540 passed, 1 skipped, 12 deselected**, with **100.00%** statement
  and branch coverage.
- Providers mock: **70 passed**, with **100.00%** statement and branch coverage.
- Frontend: **24 files / 99 tests**, with **100%** statements, branches,
  functions, and lines.
- Cold Docker stack: **12/12** integration checks green.

At handoff, `postgres`, `providers-mock`, `api`, and `web` were all healthy;
`GET /healthz` returned `{"status":"ok"}` and the web root returned successfully.

## Cold-start procedure and evidence

The database lifecycle is deliberately explicit. The successful clean start was:

```sh
docker compose down -v
docker compose up -d --build postgres providers-mock

cd backend
MIGRATOR_DATABASE_URL=postgresql+psycopg://migrator:migrator@localhost:15432/procuregraph \
  uv run alembic upgrade head
DATABASE_URL=postgresql+psycopg://app_rw:app_rw@localhost:15432/procuregraph \
  uv run python ../scripts/seed_demo.py

cd ..
docker compose up -d --build
```

The opt-in stack suite independently repeated the destructive cold-volume path and
passed **12 tests in 61.70 seconds**. After that suite created another fresh core
volume, the web tier was added and the final live Playwright plus demo evidence
below was generated on that same post-gate volume.

`docker compose up` alone does not own schema migration or catalog seeding. An API
started before Alembic correctly fails closed on missing schema; operators must
retain the ordering above (or put equivalent migration/seed jobs in their deploy
orchestrator).

## Definitive gate table

| Surface | Command | Result |
|---|---|---|
| Backend lock | `cd backend && uv lock --check` | **PASS** — 171 packages resolved, lock current |
| Backend full suite + coverage | `cd backend && uv run pytest -q` | **PASS** — 2,540 passed, 1 skipped, 12 stack tests deselected; 100.00% statements/branches; 37.34 s |
| Backend format | `cd backend && uv run ruff format --check src tests ../scripts` | **PASS** — 819 files formatted |
| Backend lint | `cd backend && uv run ruff check src tests ../scripts` | **PASS** |
| Backend types | `cd backend && uv run mypy` | **PASS** — 367 source files |
| Import architecture | `cd backend && uv run lint-imports` | **PASS** — 403 files, 2,453 dependencies, 7 kept / 0 broken |
| Source/test mirror | `cd backend && uv run python ../scripts/check_test_mirror.py` | **PASS** — exact-path mirror complete |
| Environment inventory | `cd backend && uv run python ../scripts/check_env_example.py` | **PASS** |
| Backend dependency audit | `cd backend && uv run pip-audit` | **PASS** — no known vulnerabilities; local package skipped as non-PyPI |
| Composed app integration | `cd backend && uv run pytest tests/integration/composition -q --no-cov` | **PASS** — 4 passed in 3.79 s |
| Docker cold stack | `cd backend && uv run pytest tests/integration/stack -m stack -q --no-cov` | **PASS** — 12 passed in 61.70 s |
| Compose render | `docker compose config --quiet` | **PASS** |
| Providers lock | `cd providers-mock && uv lock --check` | **PASS** — 123 packages resolved, lock current |
| Providers format/lint/types | `uv run ruff format --check src tests && uv run ruff check src tests && uv run mypy` | **PASS** — 36 files formatted; 17 sources typed |
| Providers full suite | `cd providers-mock && uv run pytest -q` | **PASS** — 70 passed; 100.00% statements/branches; 3.84 s |
| Providers dependency audit | `cd providers-mock && uv run pip-audit` | **PASS** — no known vulnerabilities; local package skipped as non-PyPI |
| Frontend clean install | `cd frontend && npm ci` | **PASS** — 281 packages; 0 vulnerabilities |
| Frontend lint | `cd frontend && npm run lint` | **PASS** — zero warnings |
| Frontend types | `npx tsc --noEmit && npx tsc -p e2e/tsconfig.json --noEmit` | **PASS** |
| Frontend unit coverage | `npm run test -- --coverage` | **PASS** — 24 files, 99 tests; 100% statements/branches/functions/lines |
| Frontend production build | `npm run build` | **PASS** |
| Playwright fixture mode | `npm run test:e2e` | **PASS** — 3/3 in 9.5 s |
| Playwright live mode | three specs with `STACK_BASE_URL=http://127.0.0.1:4173` | **PASS** — happy 1/1, SSE 1/1, attack 1/1 |
| Deterministic demo | `API_AUTH_SECRET=procuregraph-local-api-auth make demo` | **PASS** — 10/10 beats |
| Demo manifest | `API_AUTH_SECRET=procuregraph-local-api-auth make demo-verify` | **PASS** — 7/7 rows |

The strict mirror check initially exposed 54 exact-path gaps left by the recent
SOLID module decomposition. Under coordinator ruling, the existing substantive
test bodies were retained at the new exact module paths rather than weakening the
gate or adding empty import placeholders. This preserves the behavioral coverage
but means the 2,540 count includes repeated execution of some retained suites; a
future no-behavior-change cleanup may deduplicate them while keeping every exact
mirror path and the 100% branch gate.

## Live-journey evidence

`STACK_BASE_URL` makes Playwright skip the browser-only fixture seam. The browser
created each mission through authenticated nginx/API requests, persisted the
attack-simulation setting, invoked `/run`, consumed the live SSE route, and waited
for the real graph's terminal ledger projection.

| Journey | Mission ID | Ledger evidence | Terminal result |
|---|---|---|---|
| Happy outcome | `c175db41-025f-442c-a84d-817dae1cd8cd` | 30 events, max seq 30 | completed, 96.40% quality, $12.07 total, credential retired |
| Incremental SSE | `3cb7c503-b6ad-4f0a-b0dd-a693dff05c71` | 30 events, max seq 30; unique DOM event ids | completed; final `Last-Event-ID` was a positive ledger seq |
| Attack beat | `553db8d3-9b65-4873-9e27-a0712a7517b3` | 34 events, max seq 34 | verified outcome, attack block, agent freeze, mission completed |

The attack mission's decisive sequence was:

| Seq | Event | Evidence |
|---:|---|---|
| 29 | `verification.completed` | `quality_bp=9640`, 1,000 tickets, verified |
| 30 | `injection.flagged` | `embedded_payment_instruction`; `proposal_created=false` |
| 31 | `payment.proposed` | labeled attack substitution for GiftCardHub, $5.00 |
| 32 | `policy.blocked` | `block_class=security`; no rail execution |
| 33 | `agent.frozen` | `reason=security_block` |
| 34 | `mission.completed` | spent 1,207 minor, remaining 793 minor |

The machine-readable block reasons observed at seq 32 were exactly:

```text
merchant_not_allowed
outside_mandate_scope
task_link_missing
```

The rule projection showed `MerchantAllowlisted FAIL`,
`OutsideMandateScope FAIL`, and `TaskLinked FAIL`; `WithinEnvelope PASS` makes
clear that this was a security/scope block, not merely an over-budget block. The
stage-one prompt defense produced no proposal. The stage-two forced proposal
produced no rail/card event, then revoked the grant in the policy payload and
froze the agent.

## Demo evidence on the same cold volume

The final demo mission was `5fa51cda-d1b1-4939-93b2-30ee869a738d`. All ten beats
held: paid evidence planning, pre-cost floor rejection, deterministic selection,
active-card merchant mismatch decline, $12.00 scoped-card settlement, retired-card
decline, stage-one injection suppression, stage-two $5.00 security block, 96.40%
outcome verification, and reconciliation/journal identity.

`make demo-verify` then passed all seven rows. It observed three audition providers,
two mock x402 settlement references, scoring policy `scoring-v1-demo` hash prefix
`3033012ca47226a5`, the merchant-locked $12.00 Rain credential, zero rail/card
events for the attack proposal, 1,207 minor committed, a valid ledger chain, and
34 events available through the registered SSE route.

## What LIVE and MOCK mean here

| Component | Final journey mode | What was actually exercised |
|---|---|---|
| Browser/web | **LIVE application path** | Chromium against composed nginx at `:4173`; no fixture query string |
| API/auth | **LIVE application path** | Composed FastAPI at `:8000`, bearer auth, real mutation/read routes |
| Mission graph | **LIVE application path** | Real compile/discover/audition/select/policy/payment/verify graph |
| Persistence/SSE | **LIVE application path** | Fresh PostgreSQL volume, append-only hash chain, live SSE projection |
| Provider calls | **MOCK external provider** | Real HTTP to the composed deterministic `providers-mock` service |
| LLM | **MOCK** | Pinned fixture client; no OpenAI request |
| x402 facilitator/chain | **MOCK** | Facilitator mode labeled MOCK; no funded-wallet or Monad settlement claim |
| Rain issuer/venue | **MOCK** | In-process mock issuer and authorization surface; no Rain sandbox claim |

Thus “live Playwright” proves the deployed application path and real backend state
machine, not real-money/on-chain/venue conformance.

## Live-failure repairs made during verification

Each behavior change below was a surgical response to an observed live-mode
failure:

1. Playwright live mode now sends the local API bearer secret and completes the
   persisted setup switch plus `/run` transition before stream assertions.
2. A newly created API mandate remains in the UI's pre-run phase even though its
   domain status is `active`; this prevents the page from falsely treating creation
   as an already-running graph.
3. Only on the all-MOCK rung, mission creation idempotently provisions the scoped
   demo-agent grant required by browser-created missions. x402 LIVE, Rain LIVE, or
   OpenAI LIVE composition does not receive this scaffold.
4. Re-submitting the already-gated active prompt now performs the documented human
   reactivation of a frozen agent and emits only the new activation event. This is
   what lets an operator/demo seed recover after the security journey freezes the
   shared demo agent.
5. Live assertions use the backend's canonical provider ids, cost labels, injection
   flag, and `TaskLinked` rule name, while fixture mode keeps its presentation
   vocabulary. MOCK settlements no longer require a fabricated explorer link.

The only other source edit was a mechanical `ruff format` correction in
`providers-mock`; it changed no behavior.

## Plug-the-keys runbook

Start from `.env.example`, keep the real values in an operator-owned `.env`, and
never commit them. Every live subsystem also requires a non-default
`APP_ENCRYPTION_KEY`; API mutations require `API_AUTH_SECRET`.

### OpenAI real key and credentialed eval

Use a project-scoped service-account key with API billing (a ChatGPT subscription
is not API billing):

```sh
export OPENAI_API_KEY='sk-...'
export OPENAI_MODEL='gpt-4o-mini'
export APP_ENCRYPTION_KEY='<32-plus-random-characters>'
export API_AUTH_SECRET='<random-api-bearer-secret>'

make eval
make eval ROLE=buyer
```

`make eval` runs every pinned role; `make eval ROLE=buyer` is the focused rerun.
Before promoting the OpenAI rung, satisfy the readiness requirements in
`docs/plan/00-readiness.md`: one Structured Outputs call against the exact checked-in
schema and one bounded 25-call/60-second burst. The eval command is the gate
authority; Langfuse is the reporting mirror.

### x402 live Monad testnet

These are the verbatim runtime flips and pinned testnet values from `.env.example`:

```sh
export X402_LIVE=1
export X402_FACILITATOR_MODE=live
export MONAD_RPC_URL='https://testnet-rpc.monad.xyz'
export MONAD_CHAIN_ID=10143
export MONAD_USDC_ADDRESS='0x534b2f3A21130d7a60830c2Df862319e593943A3'
export X402_FACILITATOR_URL='https://x402-facilitator.molandak.org'
export X402_LIVE_RESOURCE_URL='https://<real-x402-resource>'
export X402_BUYER_PRIVATE_KEY='0x...'
export X402_SPARE_BUYER_PRIVATE_KEY='0x...'
export X402_BUYER_ADDRESS='0x...'
export X402_SPARE_BUYER_ADDRESS='0x...'
export X402_SELLER_ADDRESS='0x...'
export APP_ENCRYPTION_KEY='<32-plus-random-characters>'
export API_AUTH_SECRET='<random-api-bearer-secret>'

make canary
cd backend
uv run python ../scripts/x402_live_smoke.py
```

Funding and role prerequisites from `docs/plan/00-readiness.md`:

- The primary and spare buyer addresses must each hold at least **$2 testnet
  USDC**. They need USDC, not MON, because the hosted facilitator pays gas.
- Buyer, spare buyer, seller, and facilitator signer must be distinct roles; never
  reuse one wallet across them.
- The RPC must report chain **10143**, and facilitator `/supported` must advertise
  x402 version 2, scheme `exact`, network `eip155:10143`.
- The smoke must settle **$0.01**, print a transaction hash and explorer URL, and
  observe a settled receipt. Replay the same payment identifier in the venue
  procedure and prove it does not double-charge before promotion.
- For the self-hosted fallback only, additionally set
  `X402_FACILITATOR_SIGNER_PRIVATE_KEY=0x...` and fund that signer with MON for gas.

### Rain sandbox conformance pass

Obtain the complete organizer package first: pre-KYC test identity, company/product
entitlement, sandbox funding or spending power, API ACL, an authorization simulator,
two known merchant ids, webhook secret, and a public HTTPS callback that can reach
`https://<public-host>/webhooks/rain`. Then set:

```sh
export MOCK_RAIN_ENABLED=0
export RAIN_API_BASE_URL='https://api-dev.raincards.xyz/v1/issuing'
export RAIN_API_KEY='...'
export RAIN_USER_ID='...'
export RAIN_COMPANY_ID='...'
export RAIN_PRODUCT_ID='...'
export RAIN_PRODUCT_REF='...'
export RAIN_WEBHOOK_SECRET='...'
export RAIN_WEBHOOK_SIGNATURE_HEADER='X-Rain-Signature'
export RAIN_WEBHOOK_TIMESTAMP_HEADER='X-Rain-Timestamp'
export RAIN_WEBHOOK_ALGORITHM='hmac-sha256'
export RAIN_WEBHOOK_TOLERANCE_SECONDS=300
export RAIN_IDEMPOTENCY_HEADER='Idempotency-Key'
export RAIN_HTTP_TIMEOUT_SECONDS=10
export RAIN_AUTHORIZATION_SIMULATOR_URL='https://<organizer-simulator>'
export RAIN_CONFORMANCE_ALLOWED_MERCHANT_ID='<allowed-merchant-id>'
export RAIN_CONFORMANCE_MISMATCH_MERCHANT_ID='<mismatch-merchant-id>'
export APP_ENCRYPTION_KEY='<32-plus-random-characters>'
export API_AUTH_SECRET='<random-api-bearer-secret>'

cd backend
uv run pytest tests/live/rain/test_conformance.py -m live -q --no-cov
```

At least one of `RAIN_PRODUCT_ID` or `RAIN_PRODUCT_REF` is required. A passing run
executes the exact sequence specified in `docs/plan/00-readiness.md`: authenticate,
read spending power, idempotently issue and retrieve a merchant-locked card, produce
allowed and merchant-mismatch authorizations, observe transaction plus webhook,
freeze, verify decline while frozen, retire, and replay the original issue key
without duplication. Also exercise valid/invalid signatures, expiry, duplicate ids,
same-id/different-payload, out-of-order delivery, polling races, and receiver restart
through the public webhook before calling the Rain rung ready.

Live composition also fails closed unless `RAIN_AUTHORIZATION_SIMULATOR_URL` names the
organizer-confirmed procedure. The live rail catalog uses that procedure and confirms
the result through Rain's transaction API; it never sends a live card reference to the
in-memory mock issuer.

## Honest residuals

1. **OpenAI was not called.** No credential was available, so `make eval`, the exact
   live structured-output call, and the 25-call rate-limit burst remain key-gated.
2. **Monad/x402 was not settled live.** No funded primary/spare wallets or real
   resource were supplied; the canary, $0.01 receipt, explorer proof, and live replay
   check remain venue-gated.
3. **Rain sandbox was not exercised.** The live adapter and disabled-by-default
   11-step test exist, but organizer credentials, entitlement, spending power,
   authorization simulator, merchant fixtures, and a public webhook venue remain
   external prerequisites. Final-review finding 3 is therefore conformance-gated:
   the mapper's community-corroborated transport shapes are resolved only by a
   successful sandbox pass, not by the credential-free suite.
4. **No final cross-surface Langfuse UI trace was inspected.** The application/ledger
   evidence is complete, but the readiness row spanning FastAPI, graph, OpenAI, HTTP,
   SQL, and a working UI deep link requires a real OpenAI run and operator UI access.
5. **Cold start remains orchestrated rather than one-command.** Migration and seed
   jobs must precede API startup as shown above.
6. **The exact-path mirror repair retains repeated substantive suites.** It is green
   and coverage-complete, but test-count/runtime deduplication is a follow-up quality
   task; it must not weaken the exact-path gate or remove behavioral assertions.

None of these residuals changes the verified MOCK result: the real composed
application path, live SSE journey, attack block, deterministic demo, and every
credential-free quality gate are green.
