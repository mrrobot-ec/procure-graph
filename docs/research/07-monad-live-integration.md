# Research 07 — Monad live integration without removing mocks

**Reviewed:** 2026-08-07  
**Scope:** the shipped backend x402 rail, deterministic provider service, readiness scripts,
and frontend proof surfaces. This document distinguishes code and live-network observations
from proposed demo improvements.

**VERIFIED** means confirmed from the checked-in code, an executable test, a live RPC or
facilitator call, or a primary specification. **INFERRED** means a recommended design or a
conclusion that has not yet been exercised end to end with a paid transaction.

## Readiness verdict

### 2026-08-08 live-normalization finding

**VERIFIED — provider prices no longer depend on LLM extraction fidelity.** A credentialed
mission exposed that the provider scout could intermittently return
`audition_price_minor=0` when the untrusted source document omitted the catalog's audition
price. The persisted zero became the deterministic x402 ceiling, so the valid BudgetFlow
2-cent and ExactFlow 5-cent challenges failed at the budget stage before any signature or
settlement attempt. The scout binding now overlays both purchase and audition prices from
the trusted `OFFER_FACTS` catalog after schema validation, drops candidates that have no
trusted catalog entry, and marks every corrected field so discovery appends a
`discovery.money_normalized` ledger event. Provider source documents also carry the exact
minor-unit catalog fields to make correct transcription likely, but this is only a quality
improvement: persisted money is guaranteed by deterministic code, not model output.

**VERIFIED — live promotion complete.** On 2026-08-07 (America/New_York), the funded
ExactFlow smoke settled through the official Molandak facilitator, its receipt was
re-verified by Monad RPC, and a fresh live demo mission settled both paid auditions.
`X402_LIVE=1`, `X402_FACILITATOR_MODE=live`, and the live ExactFlow resource are now proven
end to end; the mock path remains available by deliberate configuration.

**VERIFIED — mocks remain intact.** Live mode does not replace ExactFlow, BudgetFlow, or
LegacyBatch with external businesses. The deterministic provider implementations remain in
`providers-mock/`; live mode changes the x402 payment authorization and settlement behind
the first two providers from a canned facilitator result to a Monad testnet transaction.

**VERIFIED — the documented three-rung ladder is only partially composed today.** The
official → self-hosted → local-mock ordering and capability probe exist as tested library
functions, but the running API and provider process each receive one facilitator URL. The
self-hosted service is not present in the current Compose stack, and the automatic selector
is not called by either composition root. Today an operator selects a rung by configuration;
there is no automatic production failover between all three.

## What is live-capable already

| Capability | Status | Evidence |
|---|---|---|
| x402 v2 exact offer on Monad testnet | **VERIFIED** | The backend accepts only `exact` on `eip155:10143` and the pinned USDC contract in `backend/src/procuregraph/infrastructure/rails/x402/payload.py:20-24,74-91,117-133`. These values match `docs/research/02-monad-x402.md:12-28`. |
| Real EIP-3009 authorization | **VERIFIED** | `ExactPayloadSigner` uses the pinned x402 SDK and carries the `payment-identifier` extension in `backend/src/procuregraph/infrastructure/rails/x402/signer.py:27-44,47-66`. Research 02 verifies that the facilitator submits the transaction and pays gas (`docs/research/02-monad-x402.md:68-73`). |
| Persist-before-send and replay safety | **VERIFIED** | The payment engine reuses the first signed payload and persists it before the paid retry (`backend/src/procuregraph/infrastructure/rails/x402/payment.py:50-74,106-147`); the provider requires and durably deduplicates `payment-identifier` (`providers-mock/src/providers_mock/x402_gate.py:122-143,184-214`). |
| Real provider-side facilitator calls | **VERIFIED** | Each paid provider gate constructs `HTTPFacilitatorClient`, runs `/verify`, executes work, then runs `/settle` (`providers-mock/src/providers_mock/x402_gate.py:101-120,184-205`). The provider composition injects the configured facilitator URL into both paid providers (`providers-mock/src/providers_mock/app.py:58-75`). |
| Settlement evidence persistence | **VERIFIED** | A successful `PAYMENT-RESPONSE` records the transaction hash on the prepared operation (`backend/src/procuregraph/infrastructure/rails/x402/payment.py:125-147`), then `payment.settled` carries `tx_hash` and `explorer_url` (`backend/src/procuregraph/application/payment/confirm_settlement.py:94-118`). |
| RPC receipt lookup | **VERIFIED** | `ReceiptVerifier` calls `eth_getTransactionReceipt` and maps `status=0x1/0x0` to settled/failed (`backend/src/procuregraph/infrastructure/rails/x402/receipt.py:22-52`). The status engine uses it when reconciling a known transaction (`backend/src/procuregraph/infrastructure/rails/x402/status.py:50-70`), and the live smoke waits for it (`scripts/x402_live_smoke.py:76-112`). |
| Explorer link in the UI | **VERIFIED** | The public event projection passes `explorer_url`/`tx_hash` (`backend/src/procuregraph/infrastructure/events/projections.py:143-153`). The mission page derives proof links (`frontend/src/pages/MissionStream.tsx:86-93,184`), the Proof drawer opens explorer links in a new tab (`frontend/src/components/ProofDrawer.tsx:35-55`), and the timeline renders the same link (`frontend/src/components/TimelinePanel.tsx:94-108`). Focused frontend tests passed on 2026-08-07. |

## How mock and live coexist today

### The switches have different authority

| Setting | What it actually controls | What it does not control |
|---|---|---|
| `X402_LIVE` | **VERIFIED:** selects the backend's live credential posture and default facilitator URL (`backend/src/procuregraph/composition/settings.py:75-104`); disables the mounted local mock facilitator (`backend/src/procuregraph/composition/routes.py:11-16`); refuses the throwaway key in live mode (`backend/src/procuregraph/composition/rails.py:285-294`). | It does not configure the separate `providers-mock` process. That process reads `X402_FACILITATOR_URL` directly (`providers-mock/src/providers_mock/settings.py:31-52`). |
| `X402_FACILITATOR_URL` | **VERIFIED:** chooses the single facilitator used by the provider gates. In live backend mode it also supplies the backend reconciliation client; otherwise the backend default is its mounted `/mock-facilitator`. | It does not prove that the URL matches the `X402_LIVE` or reporting mode. |
| `X402_FACILITATOR_MODE` | **VERIFIED:** labels the submission manifest as `MOCK` or `LIVE` (`backend/src/procuregraph/interfaces/cli/verify.py:90-110`). | It has no routing, key-selection, mount, or safety authority anywhere in runtime code. A wrong value can mislabel the demo. |

**INFERRED recommendation:** treat `X402_LIVE` as the safety authority,
`X402_FACILITATOR_URL` as the selected rung, and `X402_FACILITATOR_MODE` as an assertion
that must agree with both. Add a startup invariant in a later change so an operator cannot
accidentally label official settlement as mock, or a local canned settlement as live.

### Mock mode (`X402_LIVE=0`)

1. **VERIFIED:** the API mounts `LocalMockFacilitator` at `/mock-facilitator`; it implements
   the same `/supported`, `/verify`, and `/settle` shapes and returns deterministic fake
   transaction hashes (`backend/src/procuregraph/composition/routes.py:11-16` and
   `backend/src/procuregraph/infrastructure/rails/x402/mock_facilitator.py:26-90`).
2. **VERIFIED:** the backend signs with an explicit throwaway mock key when no buyer key is
   supplied (`backend/src/procuregraph/composition/rails.py:61-63,285-294`).
3. **VERIFIED:** the paid provider service itself is unchanged. To keep the entire path
   mock, its `X402_FACILITATOR_URL` must point to the API's mounted facilitator, which the
   Compose default expresses as `http://api:8000/mock-facilitator`
   (`docker-compose.yml:97-108`).
4. **VERIFIED:** provider work, payment-identifier conflict handling, event persistence,
   scoring, and UI rendering run through the same code as live mode. Only the facilitator
   result and transaction hash are canned.

**VERIFIED configuration hazard:** `.env.example:13-15` pairs the official facilitator URL
with `X402_LIVE=0` and a `mock` label, while Compose passes that URL to the provider service.
Operators must keep the three values coherent. This document does not edit `.env` or shared
Compose configuration.

### Live mode (`X402_LIVE=1`)

1. **VERIFIED:** settings require a non-default `APP_ENCRYPTION_KEY` whenever any subsystem
   is live (`backend/src/procuregraph/composition/settings.py:75-92`).
2. **VERIFIED:** rail composition requires `X402_BUYER_PRIVATE_KEY`; it will not fall back to
   the mock key (`backend/src/procuregraph/composition/rails.py:285-294`).
3. **VERIFIED:** the local facilitator route is not mounted
   (`backend/src/procuregraph/composition/routes.py:11-16`). Unless overridden, the backend
   facilitator becomes `https://x402-facilitator.molandak.org`
   (`backend/src/procuregraph/composition/settings.py:20-21,101-104`).
4. **VERIFIED:** the provider service must be given the same official or self-hosted URL.
   Its x402 resource server advertises the seller wallet, Monad USDC, `exact`, the USDC
   EIP-712 domain, and a 60-second window (`providers-mock/src/providers_mock/x402_gate.py:51-53,101-120`).
5. **VERIFIED:** the buyer calls the unchanged deterministic provider endpoint, receives a
   v2 `PAYMENT-REQUIRED`, signs locally, and retries with `PAYMENT-SIGNATURE`
   (`backend/src/procuregraph/infrastructure/rails/x402/payment.py:62-74,76-104,106-123`).
6. **VERIFIED:** the provider asks the configured facilitator to verify and settle. On the
   official rung, the facilitator broadcasts `transferWithAuthorization` and pays gas; the
   buyer needs USDC, not MON (`docs/research/02-monad-x402.md:35-45,68-80`).
7. **VERIFIED:** the returned transaction hash reaches the evidence ledger, SSE projection,
   timeline, and Proof drawer through the unchanged downstream path listed above.

### The facilitator ladder: implemented contract versus composed runtime

The intended order is:

1. official Monad facilitator: `https://x402-facilitator.molandak.org`;
2. self-hosted facilitator: `http://x402-facilitator:8080`;
3. local mock: `http://x402-mock:8080`.

**VERIFIED:** `facilitator_urls_from_env` produces that order, normalizes URLs, and removes
duplicates; `select_facilitator` probes `/supported` and accepts only x402 v2 `exact` on
`eip155:10143` (`backend/src/procuregraph/infrastructure/rails/x402/client.py:26-28,87-107,117-123`).
The eight focused ladder/client tests pass, including official-down and incompatible-rung
cases (`backend/tests/unit/infrastructure/rails/x402/test_client.py:106-168`).

**VERIFIED gap:** `select_facilitator` has no production caller. Backend rail composition
constructs one `FacilitatorClient` from `settings.x402_facilitator_url`
(`backend/src/procuregraph/composition/rails.py:268-282`), and the provider process constructs
one SDK client from its one configured URL (`providers-mock/src/providers_mock/x402_gate.py:101-107`).
The current Compose file contains neither `x402-facilitator` nor `x402-mock` services; the
actual local mock lives as an API mount. Therefore the three-rung helper is a contract-tested
building block, not automatic runtime failover.

**INFERRED recommendation:** before advertising automatic failover, compose a real
self-hosted facilitator with a separately funded MON signer, make both buyer and provider
resolve the same selected rung, and fail closed if their selections differ. Until then,
document rung changes as an operator action. Research 02 confirms the self-hosted SDK option
and the signer's MON requirement (`docs/research/02-monad-x402.md:85-96,197-212,216-226`).

## What flipping to live changes end to end

```text
unchanged deterministic provider job
        ↑
backend buyer ── 402 challenge ── provider x402 gate
      │                                │
      └─ real EIP-3009 signature       ├─ official/self-hosted /verify
         from funded buyer             └─ official/self-hosted /settle
                                                   │
                                            Monad testnet USDC
                                                   │
PAYMENT-RESPONSE tx hash ── prepared store ── payment.settled event
                                                   │
                                     SSE → timeline + Proof drawer
```

**VERIFIED:** domain policy, budget reservation/commit, provider classification results,
payment-identifier semantics, ledger projection, and React components do not swap. The
observable difference is that the buyer authorization can spend real testnet USDC and the
transaction hash names a Monad receipt instead of a deterministic mock hash.

**INFERRED:** demo operators should present this as “deterministic demo providers with live
Monad settlement,” not as independently operated live providers.

## Deeper Monad-native demo options

### 1. Surface explorer evidence — already implemented

**VERIFIED:** no frontend change is required. `payment.settled.explorerUrl` produces both a
timeline link and an `explorer` entry in the Proof drawer. The drawer uses `target="_blank"`
and `rel="noreferrer"` (`frontend/src/components/ProofDrawer.tsx:35-55`), and projection
coverage includes an actual Monad testnet URL (`frontend/src/state/projections.test.ts:363-414`).

**VERIFIED current-web observation:** `https://testnet.monadexplorer.com` redirects to
MonadVision at `https://testnet.monadvision.com`; existing `/tx/{hash}` links continue to
resolve. Monad also documents multiple explorers. Keeping the stable redirect is acceptable
for the demo; moving the base URL to a configuration value is an optional later cleanup.

**INFERRED enhancement:** add an “RPC verified” badge beside the link only after receipt
verification succeeds. Do not infer verification merely from the presence of a transaction
hash or an explorer URL.

### 2. Re-verify every live receipt with `eth_getTransactionReceipt`

**VERIFIED:** the primitive exists but the normal happy path trusts a successful
`PAYMENT-RESPONSE`; `ReceiptVerifier` is used in reconciliation and the standalone smoke,
not as a prerequisite for every direct `payment.settled` event. The current verifier checks
only the receipt `status`, not transaction hash equality, chain ID, token address, recipient,
amount, or the USDC `Transfer` log.

**VERIFIED primary-source basis:** Ethereum JSON-RPC defines
`eth_getTransactionReceipt(hash)` and returns `null` while no receipt is available, then a
receipt whose `status` is success or failure. This matches the repository's three-state
`SETTLED`/`FAILED`/`UNKNOWN` model. See the
[Ethereum JSON-RPC reference](https://ethereum.org/developers/docs/apis/json-rpc/#eth_gettransactionreceipt).

**INFERRED implementation option:** after receiving `PAYMENT-RESPONSE`, persist the hash as
submitted, poll receipt state outside the database transaction, and emit `payment.settled`
only after `status=0x1`. Persist at least `blockHash`, `blockNumber`, `transactionHash`, and
the verified-at timestamp. For stronger evidence, decode the USDC `Transfer` log and compare
token address, buyer, seller, and atomic amount to the persisted prepared payload. A timeout
must remain `settlement_unknown`; it must never trigger a blind re-sign or release funds.

### 3. Show live USDC balances

**VERIFIED:** the canary already implements the exact read primitive: ABI-encode
`balanceOf(address)` (`0x70a08231`), call the pinned USDC contract with `eth_call`, and divide
the result by six decimals (`scripts/canary.py:127-137,177-201`). ERC-20 defines
`balanceOf(address)` and Monad's x402 guide pins the testnet USDC address and six-decimal
smallest-unit pricing (`docs/research/02-monad-x402.md:16-28,46-73`). See also
[ERC-20](https://eips.ethereum.org/EIPS/eip-20#balanceof) and the
[Ethereum `eth_call` reference](https://ethereum.org/developers/docs/apis/json-rpc/#eth_call).

**VERIFIED gap:** no backend read model or frontend component exposes those live balances.

**INFERRED implementation option:** add a narrow backend balance-query port using the same
RPC adapter, then expose buyer/spare/seller balances plus `observed_at` and chain ID through
an authenticated read endpoint. Fetch on Proof-drawer open and after a settlement rather
than on every SSE event. The browser must never receive private keys or call the RPC with
secret material. Label unavailable/stale reads explicitly and keep mock mode deterministic
with a contract-compatible fake.

For the demo, a compact Proof-drawer card could show:

- buyer USDC before → after;
- seller USDC before → after;
- atomic settled amount and transaction hash;
- receipt status, block number, and “RPC verified at” timestamp.

This makes the explorer link, receipt proof, and balance movement one coherent evidence
story instead of three unrelated widgets.

## Verification performed on 2026-08-07

| Check | Result | Status |
|---|---|---|
| `cd backend && uv run python ../scripts/canary.py` in a shell that had not imported `.env` | RPC and facilitator passed; both wallet rows failed closed with “required wallet address is missing.” | **VERIFIED** process-boundary behavior, not a protocol bug. |
| Same canary with the operator-managed `.env` imported, before funding completed | RPC `10143` passed; official facilitator advertised v2 `exact` on `eip155:10143`; primary buyer was 20.00 USDC; spare buyer was 0.00 USDC and failed the 2.00 minimum. | **VERIFIED** fail-closed funding gate. |
| `make canary` after funding completed | RPC and facilitator passed; primary and spare buyers each reported 20.00 USDC; `CANARY OK`. | **VERIFIED** funding gate is now satisfied. |
| Configured address/key consistency | Both buyer and spare public addresses match their private keys. | **VERIFIED**, without printing secrets. |
| Backend facilitator client/ladder tests | 8 passed. | **VERIFIED**. |
| All backend x402 infrastructure tests | 91 passed. | **VERIFIED**. |
| Provider x402 gate tests | 14 passed after removing an order-dependent fixture bug: the multi-instance test now uses the migrated, least-privileged `app_rw_dsn`. | **VERIFIED**. |
| Full provider suite | 70 passed with 100% statement and branch coverage; ruff, formatting, and mypy also passed. | **VERIFIED**. |
| Stack marker discovery with `-m stack -k x402` | No x402-named stack test exists (13 stack tests deselected). The nearest stack test had been sending an invalid provider body, so it could pass on 422 without reaching x402; it now sends a valid item and requires 402, `PAYMENT-REQUIRED`, v2, and `eip155:10143`. The already-running shared stack was checked directly with those assertions rather than invoking its destructive cold-stack fixture. | **VERIFIED**. |
| Frontend Proof/Timeline/projection tests | 23 passed across three focused files. | **VERIFIED** explorer rendering. |
| Repository quality gates | `make lint` passed; `make test` passed, including the 100% backend coverage gate. | **VERIFIED**. |

## Live promotion evidence — 2026-08-07

**VERIFIED — live smoke.** The originally planned $0.01 ceiling did not match the configured
ExactFlow audition resource: that real demo route requires an `items` request and quotes its
catalog price of $0.05. `scripts/x402_live_smoke.py` now sends that production-shaped request,
keeps a hard five-cent ceiling, and fails closed unless the decoded 402 quote equals exactly
$0.05. The environment-loaded smoke returned `receipt_state=settled`:

- Transaction: `0x588a2569d8b82738df6574e472da1756a473d0f0a887bdb74794f58a1bd12afb`
- Explorer: https://testnet.monadexplorer.com/tx/0x588a2569d8b82738df6574e472da1756a473d0f0a887bdb74794f58a1bd12afb
- Independent `eth_getTransactionReceipt`: `status=0x1`, block `0x317246d`, transaction
  target `0x534b2f3a21130d7a60830c2df862319e593943a3` (Monad testnet USDC).

**VERIFIED — fail-closed live compilation.** A fresh-key run of the old terse request was
rejected with HTTP 422 rather than inventing authority: the compiler reported the missing
budget pools, categories, recurrence rule, expiry, and ambiguous dollar amount. The demo's
default request now states those normalized constraints explicitly; optional
`DEMO_IDEMPOTENCY_KEY` and `DEMO_NL_REQUEST` overrides permit a fresh live run while keeping
the deterministic defaults.

**VERIFIED — one fresh live end-to-end mission.** Mission
`22248dc3-7ea1-4b8c-a7c4-e9039f1fd9b9` ran with unique key
`demo-live-1786160669` and completed all ten scripted beats. Its ledger contains **two
settled x402 auditions**:

- ExactFlow ledger settlement (`audition.completed`, sequence 16, five cents):
  `0x890e68c633527f06e1c720344b46cd6e396cf09710de947026f9cda5cdbe1238`
  ([explorer](https://testnet.monadexplorer.com/tx/0x890e68c633527f06e1c720344b46cd6e396cf09710de947026f9cda5cdbe1238)); RPC returned
  `status=0x1` in block `0x317289d`.
- BudgetFlow ledger settlement (`audition.completed`, sequence 17, two cents):
  `0x68ae752bb4fdbfa5215f18ca23c5f135139a07dd729070b440c6541d570ba927`
  ([explorer](https://testnet.monadexplorer.com/tx/0x68ae752bb4fdbfa5215f18ca23c5f135139a07dd729070b440c6541d570ba927)); RPC returned
  `status=0x1` in block `0x317289d`.

The environment-loaded `make demo-verify` reported facilitator mode `LIVE`, passed all seven
rows, and ended with **`ALL ROWS EVIDENCED`**. The same command without importing `.env`
still validates all rows but displays its reporting-only default `MOCK`, confirming why
`X402_FACILITATOR_MODE` must be loaded for an honest label.

## Exact promotion sequence

Do these in order; do not skip forward because a later step can spend testnet USDC.

1. **Funding — complete for the official rung:** primary and spare buyers each have 20.00
   Monad-testnet USDC. If the self-hosted rung will be used, separately fund its signer with
   MON. **VERIFIED requirement:** `docs/plan/00-readiness.md:55-60` and
   `docs/research/02-monad-x402.md:197-212`.
2. **Canary — complete:** export/import the operator-managed environment, then run the
   requested command exactly: `cd backend && uv run python ../scripts/canary.py`. The
   environment-loaded run now returns `CANARY OK`; a bare shell intentionally fails closed.
3. **Live smoke — complete:** configure `X402_LIVE_RESOURCE_URL` for the real $0.05
   ExactFlow x402 v2 audition resource, then
   run `cd backend && uv run python ../scripts/x402_live_smoke.py`. Require a transaction
   hash, explorer URL, and `receipt_state=settled`. Then run a separate replay check that
   reuses the persisted signed payload and payment identifier; the current smoke script
   generates a fresh id on every invocation and does not itself prove live replay safety.
4. **Flip — complete:** after the smoke passed, the operator set `X402_LIVE=1` and
   `X402_FACILITATOR_MODE=live`, kept API and provider on the same verified facilitator URL,
   and restart the stack. Live startup must have the buyer key and a non-default
   `APP_ENCRYPTION_KEY`.
5. **Demo proof — complete:** one fresh mission settled two auditions, the ledger verifier
   returned `ALL ROWS EVIDENCED`, and both hashes returned successful Monad receipts. Keep
   the mock values documented so the operator can deliberately return to the canned rung.

The completed handoff was: **funding → green canary → green $0.05 ExactFlow live smoke →
`X402_LIVE=1` → fresh demo → `ALL ROWS EVIDENCED`**, with
`X402_FACILITATOR_MODE=live` as the honest display label.

## Primary references

- Repository baseline: `docs/research/02-monad-x402.md`.
- [Monad x402 guide](https://docs.monad.xyz/guides/x402) — official facilitator, v2,
  `eip155:10143`, testnet USDC, and exact-scheme setup.
- [Monad testnet network information](https://docs.monad.xyz/developer-essentials/testnet)
  — current RPC/explorer/faucet inventory.
- [x402 v2 specification](https://github.com/coinbase/x402/blob/main/specs/x402-specification-v2.md).
- [Ethereum JSON-RPC API](https://ethereum.org/developers/docs/apis/json-rpc/).
- [ERC-20](https://eips.ethereum.org/EIPS/eip-20).
