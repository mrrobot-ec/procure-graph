# Research 01 — Rain API Surface

> **ERRATA (2026-08-04, evidence-tier correction):** this file's "VERIFIED (secondary
> source)" tier for community-SDK-derived facts is too strong. Re-read every claim under
> four tiers: **Observed** (tested directly against Rain's API — the §2 live probes),
> **Official product behavior** (stated by Rain marketing/onboarding — behavior, not
> wire shape), **Community-corroborated** (the Rust SDK — shapes the mock, must NOT
> define the final transport contract), **Unresolved** (sandbox-confirmation required —
> §6). The Rain adapter's transport mapping is finalized only by the live conformance
> pass defined in docs/plan/00-readiness.md.

Task: map Rain's publicly available API for scoped virtual card issuance so ProcureGraph's
mock adapter matches the real thing and can be swapped for the sandbox in one file.

Every claim is tagged **VERIFIED** (observed directly, source given) or **INFERRED**
(reconstructed from public secondary sources; must be confirmed against the real sandbox).

---

## 0. CRITICAL: two different companies are named "Rain"

The task brief pointed at `stg-api.rain.one/api-docs/`, `dev-api.rain.one/api-docs/` and
`rain-4.gitbook.io/rain-docs`. **These belong to a different company** — a
prediction-market / pools platform ("RAIN", rain.one). I loaded the staging Swagger UI in a
real browser (it is Cloudflare-challenge-protected, which is why plain HTTP fetches get 403)
and extracted its full OpenAPI spec (74 paths): the endpoints are `/pools/*`,
`/investments/*`, `/orders/*`, `/oracles`, `/rain-token/total-burned`, `/follow/*`,
`/comments/*` — prediction pools, PNL, social features. Zero card/payment endpoints.
The matching GitBook covers "Smart Contract Architecture", "Factory Pool Deployer
Interface", "RainPool Interface". **VERIFIED** (spec extracted 2026-08-03; saved copy in
session scratchpad `rain-one-spec.json`).

The hackathon partner ("Raingentic Commerce Hackathon", Rain + Monad, NYC Aug 8–9 2026 —
https://luma.com/encode-2gj9) is **Rain the stablecoin card-issuing platform**:
- Marketing site: https://www.rain.xyz (cards, Agent Control Layer, 150+ countries)
- Developer docs: https://docs.rain.xyz — **gated behind an access code** (verified: the
  page renders "Access Restricted / provide your access code below"). No Wayback Machine
  snapshots exist.
- Live API: `https://api.raincards.xyz/v1/issuing` (prod) and
  `https://api-dev.raincards.xyz/v1/issuing` (dev). **VERIFIED** — see §2.

Everything below is about the correct Rain (rain.xyz / raincards.xyz).

## 1. Primary public source for the API shape

`docs.rain.xyz` is access-gated and the Swagger for rain.xyz is not public. The best
public source found is the MIT-licensed community SDK
**https://github.com/yezz123/rain-rust-sdk** ("rain-sdk" v1.2.0, last commit 2026-01-08),
which states "All 71 non-deprecated endpoints fully implemented … fully aligned with the
official OpenAPI specification". I cross-checked it against the live dev API (§2) and the
paths respond as the SDK predicts. Treat SDK-derived facts as **VERIFIED (secondary
source)** — high confidence on paths/shapes as of Jan 2026, but the SDK predates the
June 2026 Agent Control Layer release, so agent-scoped-card fields are missing from it (§5).

## 2. Verified facts

| # | Fact | Source |
|---|------|--------|
| 1 | Base URLs: prod `https://api.raincards.xyz/v1/issuing`, dev `https://api-dev.raincards.xyz/v1/issuing` | SDK `src/config.rs`; corroborated live (below) |
| 2 | Auth = static API key in an `Api-Key` HTTP header (no OAuth) | SDK `src/auth.rs`; live probe: `GET /v1/issuing/cards` without key → `401 {"statusCode":401,"error":"Unauthorized","message":"headers is missing required property 'api-key'"}`; with a bogus key → `"Invalid api key"` (2026-08-03) |
| 3 | Error envelope: `{"statusCode": int, "error": str, "message": str}` | live probe above |
| 4 | `GET /cards` and `GET /transactions` exist on dev (both 401 without key, not 404) | live probe 2026-08-03 |
| 5 | API keys are manageable via API: `POST /keys` (`{name, expiresAt}` → `{id, key, name, expiresAt}`), `DELETE /keys/{keyId}` | SDK `src/api/keys.rs`, `src/models/keys.rs` |
| 6 | Card create = `POST /users/{userId}/cards` (cards belong to a KYC'd user under a company) | SDK `src/api/cards.rs` |
| 7 | Card fields: `type` (`virtual`\|`physical`), `status` (`notActivated`\|`active`\|`locked`\|`canceled`), `limit {amount /*cents*/, frequency}`, `configuration {displayName, productId, productRef, virtualCardArt}`, `billing {line1,line2,city,region,postalCode,countryCode}`; response adds `id (uuid)`, `userId`, `companyId`, `last4`, `expirationMonth`, `expirationYear`, `tokenWallets[]` | SDK `src/models/cards.rs` |
| 8 | Limit frequencies: `per24HourPeriod`, `per7DayPeriod`, `per30DayPeriod`, `perYearPeriod`, `allTime`, `perAuthorization` — `perAuthorization` caps any single authorization | SDK `src/models/cards.rs` |
| 9 | Lifecycle = `PATCH /cards/{cardId}` with `{status: "locked"}` (freeze), `{status: "canceled"}` (retire), or new `limit` | SDK `src/api/cards.rs`, `UpdateCardRequest` |
| 10 | PAN/CVC retrieval is a separate call with an extra `SessionId` header, returning AES-encrypted payloads: `GET /cards/{cardId}/secrets` → `{encryptedPan: {iv, data}, encryptedCvc: {iv, data}}` | SDK `src/api/cards.rs`, `src/models/cards.rs` |
| 11 | Transactions: `GET /transactions` filterable by `companyId, userId, cardId, type[], authorizedBefore/After, postedBefore/After, cursor, limit`; discriminated union on `type`: `spend`\|`collateral`\|`payment`\|`fee` | SDK `src/models/transactions.rs` |
| 12 | Spend (card) transaction fields: `amount, currency, authorizedAmount, authorizationMethod, merchantName, merchantCategory, merchantCategoryCode, merchantId, cardId, cardType, userId, status (pending\|reversed\|declined\|completed), declinedReason, authorizedAt, postedAt, memo, receipt` — i.e. **card authorizations (incl. declines with reason) are queryable per card** | SDK `src/models/transactions.rs` |
| 13 | Balances: `GET /balances` (and `/users/{userId}/balances`, `/companies/{companyId}/balances`) → `{creditLimit, pendingCharges, postedCharges, balanceDue, spendingPower}` (cents) | SDK `src/api/balances.rs`, `src/models/balances.rs` |
| 14 | Webhook *delivery log* is queryable: `GET /webhooks?resourceId&resourceType&resourceAction&…` → `[{id, requestBody, requestSentAt, responseReceivedAt}]`. Events are keyed by `resourceType` + `resourceAction` | SDK `src/api/webhooks.rs`, `src/models/webhooks.rs` |
| 15 | Funding is stablecoin-collateral based: `Contract` objects per chain (`chainId`, `controllerAddress`, token balances w/ `advanceRate`), fiat onramps (ACH/RTP/wire), `POST /payments {amount, walletAddress, chainId}` → deposit `{address}`, and EIP-712-style withdrawal/payment signature endpoints (`GET /signatures/withdrawals?token&amount&adminAddress&recipientAddress…`, status `pending`/`ready` + `{signature: {data, salt}, expiresAt}`) | SDK `src/models/contracts.rs`, `src/api/payments.rs`, `src/models/signatures.rs` |
| 16 | Onboarding is KYC-first: `POST /applications/user/initiate` (name/email/walletAddress) → application; statuses `approved, pending, needsInformation, needsVerification, manualReview, denied, locked, canceled`. Cards attach to approved users | SDK `src/api/applications.rs`, `src/models/common.rs` |
| 17 | Agent Control Layer (announced June 9 2026, beta): programmatic controls incl. "acceptable merchant category codes, approved merchants or payment recipients, transaction amounts, transaction frequency, the number of active agent cards permitted at any given time, and card expiry"; "scoped virtual cards, each locked to a specific merchant, amount, and task"; single-use cards issuable in real time by authorized agents; enforcement at issuance, not retroactive | https://www.prnewswire.com/news-releases/rain-releases-agent-control-layer-bringing-programmatic-spending-guardrails-to-agentic-payments-302794541.html ; https://www.rain.xyz/resources/introducing-the-agent-control-layer |
| 18 | Partner integration flow: review API docs → request sandbox access → sandbox credentials provisioned per team | https://www.rain.xyz/resources/launch-a-card-program-with-rain |
| 19 | Hackathon: "Build the best use case that uses Rain and involves agentic commerce"; Rain+Monad workshops on site; Monad is an x402 Foundation member | https://luma.com/encode-2gj9 |

## 3. Endpoint reference (Rain Issuing API, base = `…/v1/issuing`)

Methods/paths from the SDK (VERIFIED secondary, Jan 2026); ⭐ = directly relevant to ProcureGraph.

| Area | Endpoint | Purpose |
|------|----------|---------|
| Keys | `POST /keys` · `DELETE /keys/{keyId}` | Create/revoke API keys (`{name, expiresAt}`) |
| Applications | `POST /applications/user/initiate` · `POST /applications/user` · `GET/PATCH /applications/user/{userId}` · `POST /applications/user/{userId}/document` · company equivalents under `/applications/company…` | KYC/KYB onboarding |
| Users | `GET /users` · `GET/PATCH/DELETE /users/{userId}` · `GET /users/{userId}/charges` | User management |
| Companies | `GET /companies` · `GET/PATCH /companies/{companyId}` · `POST /companies/{companyId}/users` · `POST /companies/{companyId}/charges` | Company management |
| ⭐ Cards | `POST /users/{userId}/cards` | **Issue card** (`CreateCardRequest`, §2 #7) |
| ⭐ Cards | `GET /cards?companyId&userId&status&cursor&limit` · `GET /cards/{cardId}` | List/fetch cards |
| ⭐ Cards | `PATCH /cards/{cardId}` | **Freeze (`locked`) / retire (`canceled`) / change limit** |
| Cards | `GET /cards/{cardId}/secrets` (hdr `SessionId`) · `GET/PUT /cards/{cardId}/pin` · `GET /cards/{cardId}/processorDetails` | Encrypted PAN/CVC, PIN, processor card id |
| ⭐ Transactions | `GET /transactions?cardId&type=spend&…` · `GET /transactions/{transactionId}` | **Authorization/settlement query**, incl. `status=declined` + `declinedReason` |
| Transactions | `PATCH /transactions/{transactionId}` (memo) · `GET/PUT /transactions/{transactionId}/receipt` | Memo/receipt attach |
| ⭐ Balances | `GET /balances` · `/users/{userId}/balances` · `/companies/{companyId}/balances` | `spendingPower` etc. |
| ⭐ Webhooks | `GET /webhooks?resourceType&resourceAction&resourceId…` · `GET /webhooks/{webhookId}` | Delivery-log query (subscription mgmt not in SDK → §5) |
| Contracts | `GET /contracts` · `GET/PATCH /contracts/{contractId}` · `POST /users/{userId}/contracts` · `POST /companies/{companyId}/contracts` | On-chain collateral contracts |
| Payments | `POST /payments` (also `/users/{userId}/payments`, `/companies/{companyId}/payments`) | Initiate balance repayment → deposit address |
| Signatures | `GET /signatures/payments` · `GET /signatures/withdrawals` (+ user/company scoped) | Admin signatures for on-chain collateral moves |
| Disputes | `POST /transactions/{transactionId}/disputes` · `GET/PATCH /disputes/{disputeId}` · `POST /disputes/{disputeId}/evidence` | Disputes |
| Subtenants | `GET/POST /subtenants` · `GET/PATCH /subtenants/{subtenantId}` | Platform-on-platform tenancy |
| Reports · Shipping | `GET /reports/{y}/{m}/{d}` · `/shipping-groups…` | Ops; not needed |

**INFERRED (not in SDK, implied by Agent Control Layer announcement):** additional
scoped-card parameters at issuance — merchant lock / merchant allowlist, MCC allowlist,
single-use flag, short expiry window, active-card count caps. Exact field names and
whether they ride on `POST /users/{userId}/cards` or a new agent-specific endpoint are
unknown. Our port models them explicitly so the real adapter maps them to whatever the
sandbox exposes.

## 4. Proposed Python port — `RainCardIssuer`

Design: field names mirror the verified API (snake_cased); everything the Agent Control
Layer adds but the public SDK lacks lives in `CardScope`, so the real adapter owns the
mapping and the swap stays one file (`infrastructure/rain/`). Amounts are integer cents
(VERIFIED convention). The LLM never touches this port; only the deterministic policy
engine calls it.

```python
"""Port for Rain card issuing. Implementations: MockRainCardIssuer (now),
RainSandboxCardIssuer (swap-in once sandbox creds arrive)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Protocol


class CardStatus(StrEnum):                     # VERIFIED enum values
    NOT_ACTIVATED = "notActivated"
    ACTIVE = "active"
    LOCKED = "locked"
    CANCELED = "canceled"


class LimitFrequency(StrEnum):                 # VERIFIED enum values
    PER_24_HOUR_PERIOD = "per24HourPeriod"
    PER_AUTHORIZATION = "perAuthorization"
    ALL_TIME = "allTime"


@dataclass(frozen=True)
class CardLimit:
    amount_cents: int                          # API: limit.amount (cents)
    frequency: LimitFrequency


@dataclass(frozen=True)
class CardScope:
    """Agent Control Layer scoping — INFERRED; real adapter maps to sandbox fields."""
    merchant_id: str | None = None             # exact-merchant lock
    merchant_name: str | None = None           # display/matching aid
    allowed_mccs: tuple[str, ...] = ()         # MCC allowlist, e.g. ("5734",)
    single_use: bool = False
    expires_at: datetime | None = None         # short-lived validity window
    mandate_id: str | None = None              # our correlation id (memo/metadata)


@dataclass(frozen=True)
class IssueCardRequest:
    user_id: str                               # Rain userId (uuid) the card attaches to
    limit: CardLimit
    scope: CardScope
    display_name: str | None = None            # API: configuration.displayName
    idempotency_key: str | None = None


@dataclass(frozen=True)
class Card:
    id: str
    user_id: str
    status: CardStatus
    limit: CardLimit
    scope: CardScope
    last4: str
    expiration_month: str
    expiration_year: str


class SpendStatus(StrEnum):                    # VERIFIED enum values
    PENDING = "pending"
    REVERSED = "reversed"
    DECLINED = "declined"
    COMPLETED = "completed"


@dataclass(frozen=True)
class SpendTransaction:                        # VERIFIED field set (subset)
    id: str
    card_id: str
    amount_cents: int
    currency: str
    merchant_name: str
    merchant_category_code: str
    merchant_id: str | None
    status: SpendStatus
    declined_reason: str | None
    authorized_at: datetime
    posted_at: datetime | None


@dataclass(frozen=True)
class Balance:                                 # VERIFIED field set
    credit_limit: int
    pending_charges: int
    posted_charges: int
    balance_due: int
    spending_power: int


@dataclass(frozen=True)
class WebhookEvent:
    id: str
    resource_type: str                         # e.g. "transaction", "card"
    resource_action: str                       # e.g. "created", "updated"
    resource: dict
    sent_at: datetime


class RainCardIssuer(Protocol):
    async def issue_card(self, request: IssueCardRequest) -> Card: ...
    async def get_card(self, card_id: str) -> Card: ...
    async def freeze_card(self, card_id: str) -> Card: ...        # PATCH status=locked
    async def retire_card(self, card_id: str) -> Card: ...        # PATCH status=canceled
    async def get_card_secrets(self, card_id: str) -> tuple[str, str]: ...  # (pan, cvc), mock returns test PAN
    async def list_transactions(
        self, card_id: str, *, status: SpendStatus | None = None
    ) -> list[SpendTransaction]: ...
    async def get_balance(self) -> Balance: ...
    def verify_webhook(self, headers: dict[str, str], raw_body: bytes) -> WebhookEvent: ...
    # raises WebhookSignatureError on bad signature/timestamp
```

## 5. Mock behavior spec (`MockRainCardIssuer`)

The mock also exposes one extra test-only method the real adapter never implements —
`simulate_authorization(card_id, merchant_id, merchant_name, mcc, amount_cents)` — used by
the demo's mock LegacyBatch merchant and the prompt-injection scene. Decision order
(first hit wins), mirroring "enforced at issuance/authorization" semantics:

| # | Check | Decline `declined_reason` |
|---|-------|---------------------------|
| 1 | `status != active` (frozen/retired/not activated) | `card_inactive` |
| 2 | `scope.expires_at` in the past | `card_expired` |
| 3 | `scope.single_use` and a prior `completed`/`pending` auth exists | `single_use_exhausted` |
| 4 | `scope.merchant_id` set and mismatch | `merchant_not_allowed` |
| 5 | `scope.allowed_mccs` non-empty and mcc not in it | `mcc_not_allowed` |
| 6 | `amount_cents > limit.amount_cents` remaining (perAuthorization → per-auth cap; allTime → cumulative) | `over_limit` |
| 7 | otherwise | — approved |

Every simulated auth (approved or declined) is appended to the mock's transaction store
(so `list_transactions` shows it, exactly like the real `GET /transactions?cardId=…`) and
emits a webhook event. Decline reason strings are **INFERRED** — the real API's
`declinedReason` vocabulary is unknown; the policy engine must treat it as opaque text and
key decisions off `status` only.

Approved authorization → transaction (mirrors VERIFIED `SpendTransaction` shape):

```json
{
  "id": "7b0c…", "type": "spend", "cardId": "c-123", "cardType": "virtual",
  "amount": 1200, "currency": "USD", "authorizedAmount": 1200,
  "merchantName": "LegacyBatch Inc", "merchantCategory": "computer_software_stores",
  "merchantCategoryCode": "5734", "merchantId": "mock-legacybatch",
  "status": "pending", "declinedReason": null,
  "authorizedAt": "2026-08-08T17:21:03Z", "postedAt": null
}
```

Declined (merchant mismatch — the gift-card injection scene): same shape with
`"merchantName": "GiftCardsNow", "merchantId": "mock-giftcards", "amount": 9700,
"status": "declined", "declinedReason": "merchant_not_allowed"`. Over-limit:
`"status": "declined", "declinedReason": "over_limit"` with `amount` > cap.

Webhook delivery (shape **INFERRED** from the VERIFIED log fields `resourceType`/
`resourceAction`/`requestBody`; signature scheme wholly INFERRED — industry-standard
HMAC-SHA256 à la Svix/Stripe, implemented symmetrically in mock signer + `verify_webhook`):

```json
POST /webhooks/rain   (our receiver)
X-Rain-Signature: hmac-sha256 hex of "{timestamp}.{raw_body}" with shared secret
X-Rain-Timestamp: 1786554063
{
  "id": "wh-9f2…",
  "resourceType": "transaction", "resourceAction": "created",
  "sentAt": "2026-08-08T17:21:04Z",
  "resource": { …transaction JSON as above… }
}
```

Mock event emissions: `card/created`, `card/updated` (freeze/retire),
`transaction/created` (auth, incl. declines), `transaction/updated` (posting).
`verify_webhook` rejects bad signatures and timestamps older than 5 minutes.
Determinism for the demo: mock ids are seeded (`uuid5` of mandate_id + counter), no wall-clock
dependence except `expires_at` checks, which accept an injectable clock.

## 6. Open questions for organizers (Rain team)

1. **Sandbox**: is `api-dev.raincards.xyz` the hackathon sandbox? How are team API keys +
   a pre-KYC'd user/company provisioned? (Docs flow says partnership team provisions
   sandbox credentials.) Also: access code for docs.rain.xyz.
2. **Scoped-card fields**: exact request fields for merchant lock, MCC allowlist,
   single-use, and expiry window on card creation — are they on
   `POST /users/{userId}/cards`, or a separate Agent Control Layer endpoint? Is the ACL
   beta enabled for hackathon keys?
3. **Card expiry granularity**: can a card be issued with a ~20-minute validity window
   (our demo scopes cards to a task), or is expiry month/year only, with short windows
   enforced some other way?
4. **Webhooks**: how are webhook endpoints registered (API or dashboard)? Full list of
   `resourceType`/`resourceAction` event pairs? Signature header name, algorithm, and
   secret provisioning? Is there a decline/authorization event in real time?
5. **Declines**: the canonical `declinedReason` vocabulary, and whether declined
   authorizations appear in `GET /transactions` immediately.
6. **Authorization latency**: typical time from merchant auth to webhook/transaction
   visibility in sandbox (demo must run in <3 min).
7. **Monad**: is Monad (testnet) among supported `chainId`s for collateral contracts /
   `POST /payments` funding, given the hackathon pairing — or should card funding stay on
   another chain while x402 runs on Monad?
8. **Idempotency**: does the API accept an idempotency key header on card creation?
   (Nothing in the public SDK; our port carries one regardless.)

## 7. Source list

- https://luma.com/encode-2gj9 — hackathon page (accessed 2026-08-03)
- https://www.rain.xyz/ · /cards · /resources/introducing-the-agent-control-layer ·
  /resources/launch-a-card-program-with-rain — product + integration flow
- https://www.prnewswire.com/news-releases/rain-releases-agent-control-layer-bringing-programmatic-spending-guardrails-to-agentic-payments-302794541.html — ACL capabilities (2026-06-09)
- https://github.com/yezz123/rain-rust-sdk — community SDK v1.2.0 (2026-01-08), OpenAPI-aligned
- https://docs.rain.xyz/ — official docs (access-code gated; noted, not readable)
- Live probes of `https://api-dev.raincards.xyz/v1/issuing/*` (2026-08-03) — 401 envelopes
- https://stg-api.rain.one/api-docs/ + https://rain-4.gitbook.io/rain-docs — **wrong Rain**
  (prediction-market platform); OpenAPI extracted to prove the mismatch
