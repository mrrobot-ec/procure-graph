# Rain Hackathon Sandbox — capability inventory

Authoritative source: `openapi.json` + `llms-full.txt` in this folder (pulled from
`rain-sandbox-trial.mintlify.site`, verified byte-identical on re-fetch 2026-08-08).
Base URL: `https://api-dev.raincards.xyz/v1`. Auth: `Api-Key` header on every call;
scoped-card creation additionally needs an encrypted `sessionid` header.

## Every route, and whether ProcureGraph uses it

| Route | Purpose | Status |
|---|---|---|
| `POST /issuing/users/{userId}/cards/scoped` | Create a scoped card | **USED** — the agent's purchase card |
| `GET /issuing/cards/{cardId}` | Read a card | **USED** — state checks |
| `GET /issuing/transactions` · `/{id}` | Read transactions/authorizations | **USED** — decline/settlement evidence |
| `POST /simulate/transactions/authorize` | Simulate a card authorization | **USED** — checkout + the real MCC attack decline |
| `POST /simulate/transactions/{id}/settle` | Settle an authorization | **USED** — purchase settlement |
| `POST /simulate/transactions/{id}/reverse` | Reverse a pre-settlement auth | **USED** — compensation (pre-settle) |
| `POST /simulate/transactions/{id}/refund` | Refund a settled transaction | **USED** — compensation (post-settle) |
| `POST /simulate/collateral/fund` | Fund team collateral | **USED** — sandbox collateral top-up |
| `POST /payment-accounts` · GET · DELETE | External fiat account (route source/destination) | **UNUSED — candidate** |
| `POST /payment-routes` · GET · PATCH · DELETE | Auto-route funds fiat↔on-chain | **UNUSED — candidate** |
| `POST /simulate/payment-routes` | Trigger a deposit against a route (transfer + webhook lifecycle) | **UNUSED — candidate** |

We use **8** of the ~13 capabilities. The gap is one coherent family: **payment routes +
payment accounts = Rain's fiat↔stablecoin money movement** (the "treasury / payouts" use
case Rain's own presentation calls out).

## Scoped card creation — full contract

`POST /issuing/users/{userId}/cards/scoped`, header `sessionid` (RSA-OAEP/SHA-1 encrypted
secret; recipe in `llms-full.txt`), body:

- `amountInUSDCents` (**required**, int) — the spend limit. **Rain applies a fixed 1.2×
  ceiling** on top (e.g. 4299¢ → authorizations allowed up to 5158¢) to absorb auth holds.
- `allowedMccs` (optional, string[]) — 4-digit MCC allow-list. **Non-empty ⇒ Rain declines
  any authorization whose MCC is not on the list at authorization time** (`scoped_card_mcc_not_allowed`).
  Empty/omitted ⇒ no category restriction. Unreadable MCC ⇒ approved (never declined on absence).
- `expiresAt` (optional, ISO-8601 w/ UTC offset) — absolute card expiry.

Response returns the card `id` (use as `cardId`) plus encrypted `encryptedPan`/`encryptedCvc`
inline. Response codes: `200 400 401 403 500`.

## Documented limits (thresholds are intentionally NOT published)

From `llms-full.txt` (the *Scoped Cards* reference), verbatim: *"Card creation returns a `400`
error if you exceed the **active-card or creation-velocity limit**. Rain enforces the daily
spend limit at authorization time and declines any transaction that would exceed it with the
reason `scoped_daily_spend_limit_exceeded`. **These thresholds are fixed for the hackathon
sandbox.**"* Plus a **429** concurrent-request throttle ("wait briefly and retry").

- **The numeric thresholds are not in the docs.** Our earlier "~10 cards / 24h" was an
  *empirical estimate* from hitting the 400s during the build — not a Rain-published figure.
  Ask Rain staff for the real active-card / creation-velocity numbers.
- Practical impact: card *creation* is throttled; authorize/settle/reverse/refund are not.
  One created card covers checkout + attack decline + reverse/refund in a single mission.

## Real behaviors we discovered against the live sandbox (not in the docs)

1. **`merchantName`/`merchantCategoryCode` come back space-padded** on transactions — string
   comparison must trim. (Broke the settlement verifier once; fixed.)
2. **Scoped cards auto-cancel after the first approved authorization.** A second same-card
   authorize returns HTTP `400 "Card ... is not active"` — *not* `account_credit_limit_exceeded`.
   This is the real single-use guarantee: the card self-destructs after one use. We treat the
   400 as `card_inactive` / scope-exhaustion evidence.

Evidence: `docs/review/rain-conformance-report.md`, `rain-live-enforcement.md`,
`rain-full-live-mission.md`.

## The unused capability worth using: payment routes (treasury funding / payouts)

- `POST /payment-accounts` — create an external fiat account (route source/destination).
- `POST /payment-routes` — a route that *automatically processes incoming funds*, converting
  **fiat → on-chain or on-chain → fiat** (fields: `userId`, `companyId`, `source`,
  `destination`, `refundAddress`, `senderFees`, `developerFees`).
- `POST /simulate/payment-routes` `{paymentRouteId, amount}` — triggers a transfer against the
  route "exactly as if a real deposit had triggered it," exercising the transfer + webhook
  lifecycle. Idempotency-Key supported.

**Why it fits ProcureGraph:** it makes the *money lifecycle* real end-to-end — the mission
budget can arrive through a real Rain fiat→stablecoin route (a "treasury funding" beat) before
the agent spends it on x402 benchmarks and the Rain scoped card, and provider payouts could
route on-chain→fiat. That closes the loop the demo currently abstracts (collateral is topped
up directly), and uses more of Rain's real surface — which is exactly the treasury/payouts
story Rain wants to see. Payment-route *simulation is not card-slot-limited*, so it's cheap to
demo.
