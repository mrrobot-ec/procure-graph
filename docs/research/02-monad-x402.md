# Research 02 — Monad Testnet + x402 v2

**Task:** RESEARCH TASK 2/6 for ProcureGraph (see `docs/PROJECT-BRIEF.md`).
**Date researched:** 2026-08-03. Facts marked **VERIFIED** were confirmed against a primary
source (official docs, the coinbase/x402 spec repo, package registries) or by a live network
call made today. Facts marked **INFERRED** are reasonable conclusions not directly confirmed.

---

## (a) Verified facts

### Monad testnet network parameters

| Item | Value | Status |
|---|---|---|
| Chain ID | `10143` (`0x279f`) | **VERIFIED** — live `eth_chainId` call on 2026-08-03; [ChainList](https://chainlist.org/chain/10143) |
| CAIP-2 network id (x402) | `eip155:10143` | **VERIFIED** — [Monad x402 guide](https://docs.monad.xyz/guides/x402) |
| Public RPC | `https://testnet-rpc.monad.xyz` | **VERIFIED** — [Monad docs](https://docs.monad.xyz/developer-essentials/network-information), live call worked |
| Block explorer | `https://testnet.monadexplorer.com` | **VERIFIED** — [Monad docs](https://docs.monad.xyz/developer-essentials/network-information) |
| Native token | MON (gas) | **VERIFIED** |
| MON faucet | `https://faucet.monad.xyz` | **VERIFIED** — [faucet.monad.xyz](https://faucet.monad.xyz/add-network) |
| Testnet USDC (x402 asset) | `0x534b2f3A21130d7a60830c2Df862319e593943A3` | **VERIFIED** — [Monad x402 guide](https://docs.monad.xyz/guides/x402); live `eth_call`: name=`USDC`, symbol=`USDC`, decimals=`6`, version=`2` |
| USDC faucet | `https://faucet.circle.com` (select Monad testnet) | **VERIFIED** — listed in the Monad x402 guide |
| Monad mainnet (for reference) | chain id `143` (`eip155:143`) | **VERIFIED** — facilitator `/supported` response lists it |

The USDC EIP-712 domain values needed by the `exact` scheme are therefore
`{ "name": "USDC", "version": "2" }` — **VERIFIED** by reading `name()`/`version()` from the
token contract over RPC today.

### x402 v2 protocol (what actually goes over the wire)

Primary source: [x402 v2 specification](https://github.com/coinbase/x402/blob/main/specs/x402-specification-v2.md)
and [v2 HTTP transport spec](https://github.com/coinbase/x402/blob/main/specs/transports-v2/http.md). All **VERIFIED** unless noted.

1. **Flow**: client requests resource → server replies `402 Payment Required` with payment
   requirements → client signs a payment authorization locally (no on-chain tx) → client
   retries the request carrying the signed payload → server verifies via facilitator
   (`POST /verify`) → serves the resource → settles via facilitator (`POST /settle`), which
   broadcasts the transaction on-chain and pays gas → server returns settlement info to the
   client in a response header.
2. **v2 HTTP headers** (all values are base64-encoded JSON; v1's `X-PAYMENT` /
   `X-PAYMENT-RESPONSE` are replaced):
   - `PAYMENT-REQUIRED` — server → client on the 402, carries the `PaymentRequired` object.
   - `PAYMENT-SIGNATURE` — client → server on retry, carries the `PaymentPayload`.
   - `PAYMENT-RESPONSE` — server → client on success, carries the `SettlementResponse`.
3. **`PaymentRequired` / `accepts` schema** (per the v2 spec):

   ```json
   {
     "x402Version": 2,
     "error": "human-readable message",
     "resource": { "url": "...", "description": "...", "mimeType": "..." },
     "accepts": [{
       "scheme": "exact",
       "network": "eip155:10143",
       "amount": "10000",
       "asset": "0x534b2f3A21130d7a60830c2Df862319e593943A3",
       "payTo": "0xSellerWallet",
       "maxTimeoutSeconds": 60,
       "extra": { "name": "USDC", "version": "2" }
     }],
     "extensions": {}
   }
   ```

   `amount` is in atomic token units (USDC has 6 decimals, so `"10000"` = $0.01). Networks
   use CAIP-2 (`eip155:<chainId>`).
4. **`exact` scheme**: the client signs an EIP-3009 `TransferWithAuthorization` message
   (fields `from`, `to`, `value`, `validAfter`, `validBefore`, `nonce`) as EIP-712 typed
   data against the token's domain. The signature authorizes the facilitator to move exactly
   `value` from payer to `payTo` — the facilitator submits `transferWithAuthorization` on
   chain and pays the gas, so the buyer wallet needs USDC but **no MON**. The 32-byte random
   nonce gives permanent on-chain replay protection.
5. **`PaymentPayload`**: `{ "x402Version": 2, "resource": {...}, "accepted": <the chosen
   PaymentRequirements>, "payload": { "signature": "0x...", "authorization": { from, to,
   value, validAfter, validBefore, nonce } }, "extensions": {} }`.
6. **Facilitator API**: `GET /supported` (schemes/networks/signers), `POST /verify` →
   `{ "isValid": true|false, "invalidReason"?, "payer" }`, `POST /settle` →
   `{ "success": true|false, "payer", "transaction", "network", "errorReason"? }`. Both take
   `{ x402Version, paymentPayload, paymentRequirements }`.
7. **`upto` scheme** (v2, variable/metered pricing) exists and is Permit2-based; the Monad
   guide pins `@x402/evm >= 2.12.0` for it. Not needed for our fixed-price benchmarks —
   stick with `exact`. **VERIFIED** (existence), **INFERRED** (not needed for us).

### Facilitators that support Monad testnet today

| Facilitator | Monad testnet? | Notes | Status |
|---|---|---|---|
| **Monad Foundation facilitator** `https://x402-facilitator.molandak.org` | **Yes** | Live `GET /supported` on 2026-08-03 returned x402Version **2**, schemes `exact` + `upto` on `eip155:10143` and `eip155:143`; settlement signer `0x7f6a2850669202519f0FE8aa912451238820Db86`; advertised `extensions: []`. v2-only ("version 2 and above" per docs). No API key required. | **VERIFIED (live)** |
| Coinbase CDP facilitator | No | Supports Base, Polygon, Arbitrum, World, Solana ([CDP docs](https://docs.cdp.coinbase.com/x402/welcome)) — Monad not listed. | **VERIFIED (absence in docs)** |
| thirdweb facilitator | Maybe | Advertises any-EVM-chain support via your own thirdweb server wallet + EIP-7702 gasless submission ([thirdweb docs](https://portal.thirdweb.com/x402/facilitator)). Monad-testnet operation not explicitly confirmed. | **INFERRED** (plausible fallback, unproven) |
| MonX402 (`https://monx402.com`) | Unknown | Markets itself as "a Monad-native x402 payment facilitator"; obvious API paths (`/api/supported`, `api.monx402.com/supported`) returned 404 today. Treat as immature. | **INFERRED** |
| Self-hosted (`x402Facilitator` class) | Yes | Both the Python (`x402` pip pkg) and TS (`@x402/core`) SDKs ship facilitator components you can run yourself with your own funded signer — our primary fallback. | **VERIFIED** (classes exist) |

**Recommendation:** use the Monad Foundation facilitator (`molandak.org`) as primary. It is
official, live, keyless, and v2-native.

### SDKs and exact package versions (checked against registries 2026-08-03)

| Package | Version | Role | Status |
|---|---|---|---|
| `x402` (PyPI) | **2.17.0** (2026-07-27) | Official Python SDK: client + server + facilitator; extras `[fastapi]`, `[flask]`, `[httpx]`, `[requests]`, `[evm]`, `[svm]`, `[tvm]`, `[all]` | **VERIFIED** — [PyPI](https://pypi.org/project/x402/) |
| `@x402/core` (npm) | **2.20.0** (2026-07-27) | TS core (client/server/facilitator) | **VERIFIED** — `npm view` |
| `@x402/evm` | **2.20.0** | EVM schemes (`exact` needs ≥2.2.0; `upto` needs ≥2.12.0 per Monad docs) | **VERIFIED** |
| `@x402/fetch` | **2.20.0** | TS client fetch-wrapper (`wrapFetchWithPayment`) | **VERIFIED** |
| `@x402/express` / `@x402/next` | **2.20.0** | TS server middleware | **VERIFIED** |
| `x402`, `x402-express`, `x402-fetch`, `x402-axios` (npm, unscoped) | 1.2.x (stale, Apr–May 2026) | **Legacy v1 — do not use**; the Monad facilitator is v2-only | **VERIFIED** |
| `fastapi-x402` (PyPI) | community one-liner wrapper | Not official; prefer `x402[fastapi]` | **VERIFIED (exists)** / **INFERRED (avoid)** |

### Extensions

- **payment-identifier** ([spec](https://github.com/coinbase/x402/blob/main/specs/extensions/payment_identifier.md)) — **VERIFIED, exists in the official spec repo.**
  Key `payment-identifier`. Client generates a unique id (16–128 chars, recommended
  `pay_` + UUIDv4), sent in `PaymentPayload.extensions`; server advertises
  `{ "payment-identifier": { "info": { "required": true|false } } }` in the 402. Semantics:
  same id + same payload → return cached response (idempotent replay); same id + different
  payload → `409 Conflict`; missing id when required → `400`. This maps 1:1 onto the
  project-brief requirement "every external payment operation idempotent (idempotency
  keys)" — implement it in our FastAPI seller and our client. Note: the Monad facilitator
  advertised no extensions in `/supported` today, so dedup must live in **our** resource
  server (which is where the spec puts it anyway) — **INFERRED** from the empty array.
- **Signed offers/receipts** ([spec](https://github.com/coinbase/x402/blob/main/specs/extensions/extension-offer-and-receipt.md)) — **VERIFIED: v0.6, "approved release" dated 2026-02-04.**
  Sellers sign their `accepts[]` terms (offer) and post-payment confirmations (receipt)
  via EIP-712 (fixed off-chain domain, `chainId: 1`) or JWS. Receipt payload:
  `{ version, network, resourceUrl, payer, issuedAt, transaction? }`. Wire shape "may
  evolve". Perfect fit for ProcureGraph's evidence ledger (receipt → outcome
  reconciliation); implement as optional enrichment, don't hard-depend on it.
- Other extensions in the repo (context): `bazaar.md` (discovery), `http-message-signatures.md`,
  `sign-in-with-x.md`, gas-sponsoring specs. **VERIFIED (filenames)**.

### ERC-8004 (Trustless Agents) on Monad

Source: [Monad ERC-8004 guide](https://docs.monad.xyz/guides/erc-8004), [erc-8004 contracts repo](https://github.com/erc-8004/erc-8004-contracts), [EIP-8004](https://eips.ethereum.org/EIPS/eip-8004).

| Registry | Monad testnet | Monad mainnet | Status |
|---|---|---|---|
| IdentityRegistry | `0x8004A818BFB912233c491871b3d84c89A494BD9e` | `0x8004A169FB4a3325136EB29fA0ceB6D2e539a432` | **VERIFIED** (contracts-repo README) |
| ReputationRegistry | `0x8004B663056A597Dffe9eCcC1965A193B7388713` | `0x8004BAa17C55a88189AE136b182e5fdA19dE9b63` | **VERIFIED** |
| ValidationRegistry | not deployed — "still under active update" | not deployed | **VERIFIED (absence)** |

Agents register by minting an ERC-721 whose tokenURI points to an agent card (name,
endpoints, trust models, wallet). SDK: agent0 (`https://sdk.ag0.xyz/`, TS + Python).
For ProcureGraph this is a **nice-to-have** (register our mock providers as ERC-8004 agents
for discovery credibility) — not on the demo critical path. **INFERRED** (scoping call).

---

## (b) Sequence diagram — one paid API call (Python client → paid FastAPI endpoint → Monad testnet)

```mermaid
sequenceDiagram
    autonumber
    participant PG as ProcureGraph agent<br/>(Python x402Client and eth_account)
    participant API as Provider API<br/>(FastAPI and x402ResourceServer)
    participant FAC as Monad facilitator<br/>x402-facilitator.molandak.org
    participant MON as Monad testnet<br/>(eip155:10143, USDC 0x534b…43A3)

    PG->>API: GET /benchmark
    API-->>PG: 402 Payment Required<br/>PAYMENT-REQUIRED: b64{accepts:[{scheme:"exact",<br/>network:"eip155:10143", amount:"1000000", asset:USDC, payTo:seller}]}
    Note over PG: Select "exact" offer.<br/>Sign EIP-712 / EIP-3009 TransferWithAuthorization<br/>(from, to, value, validAfter, validBefore, random nonce).<br/>Attach extensions.payment-identifier id "pay_<uuid4>".<br/>No transaction sent, no gas needed.
    PG->>API: GET /benchmark<br/>PAYMENT-SIGNATURE: b64{PaymentPayload}
    API->>API: Idempotency check on payment id<br/>(replay → return cached 200)
    API->>FAC: POST /verify {paymentPayload, paymentRequirements}
    FAC->>MON: eth_call: signature, balance,<br/>nonce-unused, validity-window checks
    FAC-->>API: { isValid: true, payer }
    API->>API: Run the benchmark job (the paid work)
    API->>FAC: POST /settle {paymentPayload, paymentRequirements}
    FAC->>MON: transferWithAuthorization(...)<br/>facilitator signer pays MON gas
    MON-->>FAC: tx receipt
    FAC-->>API: { success: true, transaction: 0x…, network: "eip155:10143" }
    API-->>PG: 200 OK with benchmark result<br/>PAYMENT-RESPONSE: b64{SettlementResponse}<br/>(optional signed receipt extension)
    Note over PG: Store tx hash and receipt in evidence ledger,<br/>link mandate → task → provider → payment → outcome
```

Verify-then-work-then-settle (shown) is the common pattern; settling before doing the work
is also valid and slightly safer for the seller on long jobs — decide per endpoint. **INFERRED** (design choice; both orders appear in ecosystem examples).

---

## (c) Recommended libraries, versions, wallet setup

### Libraries (pin these)

- **Python (buyer agent + paid provider endpoints)** — `pip install "x402[fastapi,httpx,evm]==2.17.0"` plus `eth-account` (pulled in by the evm extra) and `httpx`.
  - Client: `x402Client` + `ExactEvmScheme(signer=Account.from_key(...))`, registered for
    `"eip155:*"`; wrap outbound calls so a 402 triggers sign-and-retry.
  - Server: `x402ResourceServer(HTTPFacilitatorClient(url="https://x402-facilitator.molandak.org"))`
    + `ExactEvmServerScheme()`; build requirements with
    `ResourceConfig(scheme="exact", network="eip155:10143", pay_to=SELLER_ADDR, price=...)`.
    Use the **async** variants with FastAPI (sync variants are for Flask).
- **TypeScript (only if the React UI ever pays directly — not in the locked demo)** —
  `@x402/core@2.20.0`, `@x402/evm@2.20.0`, `@x402/fetch@2.20.0`. Avoid the unscoped
  v1 packages (`x402-express` etc.) entirely.
- **Facilitator:** `https://x402-facilitator.molandak.org` (no key). Endpoints
  `/supported`, `/verify`, `/settle`.

### Wallet setup steps (two wallets: buyer agent + seller/provider)

1. Generate two throwaway keys (e.g. `Account.create()` from eth-account, or any wallet).
   Never reuse personal keys; keys live in `.env`/compose secrets, never in the repo.
2. Add Monad testnet to a browser wallet for eyeballing: RPC
   `https://testnet-rpc.monad.xyz`, chain id `10143`, symbol MON, explorer
   `https://testnet.monadexplorer.com`.
3. Fund the **buyer** with testnet USDC from `https://faucet.circle.com` (network: Monad
   testnet). With the exact scheme the buyer needs **no MON** — the facilitator pays gas.
4. Get a little MON from `https://faucet.monad.xyz` anyway (both wallets) — needed only if
   we later self-host a facilitator or send any direct transaction. Faucets are
   rate-limited per day; fund wallets **early in the week**, not on demo day.
5. Seller wallet needs no funding at all — it only receives USDC (`payTo`).
6. Sanity check before wiring code: `curl https://x402-facilitator.molandak.org/supported`
   and confirm `eip155:10143` + `exact` are still listed; check buyer USDC balance on the
   explorer.

---

## (d) Risks and fallbacks

| Risk | Likelihood | Mitigation / fallback |
|---|---|---|
| Monad facilitator down or rate-limiting during the demo | Low–medium (it's free hackathon infra) | Ladder: (1) **self-hosted facilitator** — the pip `x402` package ships `x402Facilitator`; run it in compose with our own MON-funded signer submitting `transferWithAuthorization` directly to the RPC; (2) **mock facilitator mode** — same `/verify` `/settle` interface, returns canned success + fake tx hash; a compose env var (`X402_FACILITATOR_URL`) flips between the three. Record the backup video against the real facilitator early in the week. |
| Testnet RPC flaky / rate-limited | Medium | Alternate public RPCs exist ([ChainList](https://chainlist.org/chain/10143), thirdweb, QuickNode free tier); make the RPC URL config. Facilitator-mediated flow barely touches our RPC anyway. |
| Faucet exhaustion (USDC or MON) on demo day | Medium | Fund wallets days early; benchmarks cost cents, so one faucet drip covers the whole week. Keep a spare funded key. |
| v1/v2 confusion (old blog posts, unscoped npm packages, `X-PAYMENT` header) | High (docs ecosystem is messy) | Monad facilitator is **v2-only**. Pin pip `x402==2.17.0`, use `PAYMENT-*` headers, ignore any tutorial using `x402-express`/`X-PAYMENT`. |
| USDC EIP-712 domain mismatch (signature rejected) | Low | Domain live-verified today: name `USDC`, version `2`. Echo the `extra` field from the 402 response rather than hard-coding — the SDK does this automatically. |
| Facilitator drops testnet support before Aug 8–9 | Low | Same fallback ladder as row 1; also re-run `/supported` in CI daily this week (cheap canary). |
| Duplicate payment on retry (network blip between verify and settle) | Medium | EIP-3009 nonce makes double-settle of the *same* signature impossible on-chain; our own retries must reuse the same signed payload + `payment-identifier` id (never re-sign on retry). Implement the payment-identifier extension server-side and key our ledger on it. |
| `upto` scheme temptation (metered benchmarks) | — | Out of scope; `exact` only. Fixed benchmark prices are part of the deterministic demo. |

---

## (e) Open questions for the Monad workshop (Aug 8–9)

1. What are the rate limits / uptime expectations for `x402-facilitator.molandak.org`
   during the hackathon weekend, and is there a backup URL or an on-site instance?
2. Is the testnet USDC at `0x534b…43A3` the canonical hackathon asset, or will judges
   expect Circle's official testnet USDC (are they the same contract)? Faucet limits?
3. The facilitator advertises `extensions: []` — will it add `payment-identifier`
   pass-through (facilitator-side dedup), or is server-side dedup the blessed pattern?
4. Any plan to support the signed offer/receipt extension (v0.6) on the facilitator or in
   reference sellers? We want receipts in our evidence ledger — is an SDK helper coming?
5. `settle-before-work` vs `work-before-settle`: which ordering do Monad's reference
   implementations recommend for jobs taking >10s (our benchmark runs)?
6. ERC-8004 ValidationRegistry timeline on Monad testnet — worth wiring provider
   reputation into discovery, or should we stay on Identity+Reputation only?
7. Does the facilitator batch/queue settlements under load (affects how fast our UI can
   show a confirmed tx hash on the live timeline)?
8. Python SDK (`x402` 2.17.0) parity: the TS packages are at 2.20.0 — any known
   Python-side gaps for v2 `exact` on custom chains we should patch around?

---

## Source index

- Monad x402 guide (facilitator URL, USDC address, versions): https://docs.monad.xyz/guides/x402
- Monad network info: https://docs.monad.xyz/developer-essentials/network-information · https://chainlist.org/chain/10143
- Faucets: https://faucet.monad.xyz · https://faucet.circle.com
- x402 v2 spec: https://github.com/coinbase/x402/blob/main/specs/x402-specification-v2.md
- v2 HTTP transport (headers): https://github.com/coinbase/x402/blob/main/specs/transports-v2/http.md
- payment-identifier extension: https://github.com/coinbase/x402/blob/main/specs/extensions/payment_identifier.md
- offer/receipt extension: https://github.com/coinbase/x402/blob/main/specs/extensions/extension-offer-and-receipt.md
- Python SDK: https://pypi.org/project/x402/ (2.17.0)
- TS SDKs: npm `@x402/core|evm|fetch|express|next` (all 2.20.0, checked via `npm view`)
- Facilitator live check (2026-08-03): `GET https://x402-facilitator.molandak.org/supported`
- USDC contract live check (2026-08-03): `eth_call name()/symbol()/decimals()/version()` on `0x534b2f3A21130d7a60830c2Df862319e593943A3` via `https://testnet-rpc.monad.xyz`
- CDP facilitator networks: https://docs.cdp.coinbase.com/x402/welcome
- thirdweb facilitator: https://portal.thirdweb.com/x402/facilitator
- ERC-8004: https://docs.monad.xyz/guides/erc-8004 · https://github.com/erc-8004/erc-8004-contracts · https://eips.ethereum.org/EIPS/eip-8004
- Monad ecosystem facilitator (unverified): https://monx402.com
