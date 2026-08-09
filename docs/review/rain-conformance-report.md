# Rain live conformance report — Team 7 sandbox

Date: 2026-08-08  
Probe window: approximately 17:23–17:27 UTC  
Target: `https://api-dev.raincards.xyz/v1/issuing`  
Result: **6 PASS / 1 FAIL / 4 BLOCKED — not ready to replace the mock in today's demo**

This is the credential-arrival conformance pass required by
[`docs/plan/00-readiness.md`](../plan/00-readiness.md), lines 44–51. It compares direct
sandbox observations with the community-corroborated and explicitly inferred contract in
[`docs/research/01-rain-api.md`](../research/01-rain-api.md), especially §§4–5. A PASS
means the exact required effect was observed. Missing organizer inputs remain BLOCKED;
they are not silently counted as passes.

No API key, PAN, CVC, or webhook secret is recorded here. All three cards created during
schema/conformance probing were canceled, and a final `GET /cards` showed zero active
cards for the supplied user.

## Verdict

Keep `MOCK_RAIN_ENABLED=1` for today's demo.

The sandbox credential authenticates, has global spending power, issues virtual cards,
supports lock/cancel, and honors `Idempotency-Key` for issuance. However, the currently
mapped `spendingControls` object is silently ignored by the sandbox, so ProcureGraph
cannot yet prove merchant locking, single-use behavior, or short expiry. The package also
contains no authorization simulator procedure, conformance merchant IDs, or webhook
secret/configuration. Those omissions block the authorization, decline, transaction, and
webhook beats that make the Rain demo financially credible.

The live adapter is also not wire-conformant with this package: it requires company,
product, and webhook values that cannot be discovered here; it calls a company balance
path that returns 404; and its idempotency marker makes `displayName` exceed the observed
26-character limit.

## Discovered environment facts

These identifiers are sandbox references, not secrets. The API key remains only in
`.env`.

| Variable | Exact observed value / instruction | Evidence |
|---|---|---|
| `RAIN_API_BASE_URL` | `https://api-dev.raincards.xyz/v1/issuing` | Authenticated issuing requests returned 200. |
| `RAIN_USER_ID` | `65f8fcac-1a1d-45d0-8b75-b32b851a75f4` | `GET /users/{id}` returned an active, approved Team 7 user. |
| `RAIN_TEAM_ID` | `830467a7-43c0-45bc-9386-ab89de6cc06f` | Supplied package value; **not a company ID**: `GET /companies/{teamId}` and `/companies/{teamId}/balances` returned 404. `/subtenants` is 403, so a subtenant interpretation is unverified. |
| `RAIN_COLLATERAL_CONTRACT_ID` | `65de7ffa-f8df-474a-b129-db4efccce48b` | Supplied package value; `GET /contracts` returned 403 and `GET /contracts/{id}` returned route-level 404, so no issuing-API binding was verified. |
| `RAIN_COMPANY_ID` | **Leave unset; no value discovered. Do not copy `RAIN_TEAM_ID`.** | `GET /companies` returned `[]`; the team-ID company probes returned 404. |
| `RAIN_PRODUCT_ID` | **Leave unset; no value required or discoverable.** | `GET /products` and plausible product/program collection paths returned route-level 404. A virtual card was created with only `{"type":"virtual"}`. |
| `RAIN_PRODUCT_REF` | **Leave unset; no value required or discoverable.** | Same evidence as `RAIN_PRODUCT_ID`; issued card responses expose no product identifier. |
| `RAIN_WEBHOOK_SECRET` | **Leave unset; not supplied or discoverable.** | `GET /webhooks/configuration` returned `{}`. |
| `RAIN_AUTHORIZATION_SIMULATOR_URL` | **Leave unset; no route/procedure discovered.** | The package contains no URL and the candidate probes listed below all returned 404. |
| `RAIN_CONFORMANCE_ALLOWED_MERCHANT_ID` | **Leave unset; not supplied or discoverable.** | No authorization fixture or merchant catalog is exposed by the issuing API. |
| `RAIN_CONFORMANCE_MISMATCH_MERCHANT_ID` | **Leave unset; not supplied or discoverable.** | Same. |

There are therefore no exact new values for the coordinator to add to `.env`. Guessing
the team ID as a company ID or inventing product/merchant values would make live mode
look configured while leaving the financial controls unproved.

## Eleven-step conformance sequence

| # | Required step | Status | Direct evidence |
|---:|---|---|---|
| 1 | Authenticate | **PASS** | `GET /cards` with `Api-Key` returned HTTP 200 and an initial empty array. `GET /users/{RAIN_USER_ID}` returned an approved, active user. |
| 2 | Get balances / spending power | **PASS** | `GET /balances` returned HTTP 200 with `creditLimit=1000000`, `spendingPower=1000000`, all charges/balance due zero, currency `usd` (integer minor units). The user-scoped balance was zero; the team-as-company path was 404. |
| 3 | Issue scoped card with idempotency key | **FAIL** | Card `3225e8e6-f502-41d5-a37b-f781875ec90b` was issued active with a 1-cent `perAuthorization` limit and a durable key. The request also sent the adapter's merchant lock, single-use, and 20-minute expiry under `spendingControls`, but none were returned. A control probe sending `"spendingControls":"invalid"` still created a card, proving the property is ignored/stripped rather than validated. Amount scope passed; merchant/single-use/expiry scope did not. |
| 4 | Retrieve exact card | **PASS** | `GET /cards/3225e8e6-f502-41d5-a37b-f781875ec90b` returned the same ID, active status, and exact 1-cent `perAuthorization` limit. |
| 5 | Allowed authorization | **BLOCKED** | No organizer authorization URL or allowed merchant ID was supplied. No candidate simulator route was found. No authorization was fabricated. |
| 6 | Merchant-mismatch authorization | **BLOCKED** | No simulator/mismatch merchant exists in the package, and the attempted merchant restriction is ignored by the issuance schema. |
| 7 | Observe transaction + webhook | **BLOCKED** | `GET /transactions` and `GET /webhooks` both work and returned bare empty arrays, but without steps 5–6 there is no transaction/delivery to observe. `GET /webhooks/configuration` returned `{}` and no secret was supplied. |
| 8 | Freeze card | **PASS** | Keyed `PATCH /cards/{id}` with `{"status":"locked"}` returned HTTP 200 and `status=locked` for the conformance card. |
| 9 | Verify declined while frozen | **BLOCKED** | The freeze was observed, but no authorization simulator/merchant can create the required post-freeze decline. Lifecycle state alone is not counted as authorization evidence. |
| 10 | Retire card | **PASS** | Keyed `PATCH /cards/{id}` with `{"status":"canceled"}` returned HTTP 200 and `status=canceled`; a later GET confirmed it remained canceled. |
| 11 | Replay issuance with the same key | **PASS** | Replaying the byte-identical create request under `Idempotency-Key: procuregraph-rain-live-conformance-20260808-v2` returned the same card ID, not a duplicate. The replay returned the cached original `active` representation; a fresh GET correctly returned `canceled`, so consumers must treat the replay body as cached create output rather than current lifecycle state. |

### Card cleanup

The following test artifacts all finished `canceled`:

- `a172122e-022a-4550-9e76-55996afc472e` — minimal-schema probe.
- `128fe662-2f88-4aa0-ba05-e683405a39ae` — unknown-control validation probe.
- `3225e8e6-f502-41d5-a37b-f781875ec90b` — primary conformance card.

The first probe unexpectedly established that `type` is the only required create field;
it was canceled immediately. The control-validation probe was necessary to distinguish a
recognized-but-unreturned control object from a silently ignored additional property; it
too was canceled immediately.

## Read-only discovery results

| Request | Result | Meaning |
|---|---|---|
| `GET /companies` | 200, `[]` | No company is visible to this key. |
| `GET /companies/{RAIN_TEAM_ID}` | 404 | Team ID is not a usable company ID. |
| `GET /products` | route-level 404 | No public product collection at the researched name. |
| `GET /card-products`, `/cardProducts`, `/programs`, `/card-programs`, `/configurations`, `/card-configurations` | route-level 404 | No discoverable product/program alias. |
| `GET /cards?userId=…&limit=100` | 200, bare array | Cards endpoint and user filter work. |
| `GET /users/{RAIN_USER_ID}` | 200 | Supplied user is approved and active; response contains no `companyId`. |
| `GET /balances` | 200, flat object | Correct spending-power surface for this credential. |
| `GET /users/{RAIN_USER_ID}/balances` | 200, zero balance | User-scoped balance is not the funded Team 7 pool. |
| `GET /companies/{RAIN_TEAM_ID}/balances` | 404 | Current adapter company-balance mapping cannot use the team ID. |
| `GET /transactions` | 200, `[]` | Query surface exists, but no spend event was available. |
| `GET /webhooks` | 200, `[]` | Delivery-log surface exists, but no delivery was available. |
| `GET /webhooks/configuration` | 200, `{}` | A configuration read exists (not in research §3), but nothing is configured. |
| `GET /contracts` | 403 | Credential lacks contract-list entitlement. |
| `GET /contracts/{RAIN_COLLATERAL_CONTRACT_ID}` | route-level 404 | The researched item route is absent at this base. |
| `GET /subtenants` and `/subtenants/{RAIN_TEAM_ID}` | 403 | Team-to-subtenant mapping cannot be verified with this key. |

The public-spec candidates under the issuing base (`/openapi.json`, `/swagger.json`,
`/api-docs`, `/docs`) all returned route-level 404.

### Authorization-simulator discovery

Empty-body POST probes were used so a real schema, if present, would return validation
rather than an authorization. Every candidate returned route-level 404:

- Under the issuing base: `/authorizations`, `/authorizations/simulate`,
  `/authorization/simulate`, `/transactions/simulate`, `/sandbox/authorizations`,
  `/test/authorizations`, `/simulator/authorizations`,
  `/cards/{cardId}/authorizations`, `/sandbox/transactions`, and
  `/test/transactions`.
- At the API origin: `/v1/sandbox/authorizations`, `/v1/sandbox/authorize`,
  `/v1/authorizations/simulate`, `/v1/simulations/authorizations`,
  `/sandbox/authorizations`, `/sandbox/authorize`, `/test/authorizations`, and
  `/simulate/authorization`.

This does not prove that Rain has no simulator; it proves that the Team 7 package and
discoverable issuing surface do not provide one. An organizer-provided URL/procedure is
still required, exactly as readiness lines 18–22 anticipated.

## Exact API deltas versus research §§4–5 and the live adapter

| Surface | Sandbox observation | Delta / impact |
|---|---|---|
| Create requirements | `POST /users/{userId}/cards` accepted `{"type":"virtual"}` and returned an active card. | Product ID/ref, billing, limit, and configuration are not required by this Team 7 sandbox schema. `live/config.py:86-99` incorrectly blocks boot on company, product, and webhook values for even the issuer/lifecycle surface. |
| Limit | `limit.amount=1` and `frequency=perAuthorization` were accepted and echoed. | Research §4's integer-minor-unit limit contract is confirmed. |
| Agent controls | `spendingControls` was silently ignored even when its value was the wrong type. | `live/mapper.py:78-97` does **not** enforce the mock §5 merchant/single-use/expiry behavior. Enabling live mode with this mapper would weaken the authorization boundary. This is the primary blocker. |
| Display name | Values over 26 characters return 400: `body/configuration/displayName must NOT have more than 26 characters`. | `live/mapper.py:71-73` appends the full `[procuregraph:<idempotency key>]` marker and cannot issue the conformance request. |
| Query-before-act marker | Card list/detail responses exposed `configuration.currency` but not the submitted `displayName`. | `live/mapper.py:107-117` cannot recover a card by its display-name marker even if the marker were shortened. A proven lookup/durable local mapping is needed; do not guess. |
| Product | No product collection was found; issued cards expose no product ID/ref. | Product configuration in research §4 is not required/observable for this package. Do not invent `RAIN_PRODUCT_ID` or `RAIN_PRODUCT_REF`. |
| Company | Companies list is empty; user response has no company ID; team-as-company is 404. | `live/mapper.py:198-202` must not call the company balance path for this credential. The funded surface is `GET /balances`. |
| Balance envelope | `GET /balances` returned the five fields plus `currency` as a flat object. | Field names and minor units match research; the existing mapper can map the flat object, but it targets the wrong path. |
| Create/detail envelopes | Create and detail return flat objects; list endpoints return bare arrays. | Existing `_object`/`_items` tolerate these shapes. |
| Initial status | A virtual card is immediately `active`. | Research's enum remains valid, but conformance must not assume `notActivated`. |
| Lifecycle | `PATCH {status: locked}` and `PATCH {status: canceled}` work and return the updated card. | Research §2 #9 and the mock lifecycle vocabulary are confirmed. |
| Idempotency | Exact-key/exact-body replay returned the same ID and cached original create body; no duplicate appeared. | `Idempotency-Key` is confirmed for create. Cached replay state can be stale after lifecycle mutations, so re-read before interpreting status. |
| Transactions | Collection exists and returns a bare array; no authorization could be produced. | Read path is corroborated; spend vocabulary/status mapping remains unverified against Team 7 data. |
| Webhooks | Delivery-log collection exists; `/webhooks/configuration` exists and is empty. | Research did not list the configuration read. Mock §5's HMAC header, algorithm, envelope, and event names remain entirely unverified. |
| Contracts | List is forbidden; researched `GET /contracts/{id}` is route-level 404. | The supplied collateral contract ID cannot currently be used to infer funding/product configuration. |

## Required next actions

1. Ask Rain for the exact Agent Control Layer issuance schema and confirm that Team 7's
   key has the entitlement. Require a returned/readable control representation or an
   authorization proof before calling the card merchant-scoped.
2. Ask Rain for the sandbox authorization procedure/URL plus an allowed merchant and a
   mismatch merchant capable of producing pending, completed, declined, and reversed
   transactions.
3. Ask Rain for webhook endpoint registration, signature headers/algorithm/input,
   secret provisioning, event vocabulary, and a delivery trigger. Do not reuse the mock
   HMAC assumptions.
4. After those facts arrive, update only the live infrastructure boundary: use the global
   balance surface for this credential, stop requiring nonexistent company/product
   values, respect the 26-character display limit, replace display-name reconciliation
   with a proven idempotent lookup strategy, and map the official ACL fields fail-closed.
5. Rerun all eleven steps. Only then consider setting `MOCK_RAIN_ENABLED=0`; until then,
   present Rain authorization/decline behavior as the existing honest mock.

## Test and repository scope

Only this report was added. `.env`, runtime composition, the mock demo stack, and the
live adapter were not changed. Because no executable code changed, the repository lint
and unit-test baseline was not perturbed by this conformance run.
