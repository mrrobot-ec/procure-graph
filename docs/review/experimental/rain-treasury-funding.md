# Experimental Rain treasury payment-route exploration

> **EXPLORATION — NOT PRODUCT SCOPE.** This proven sandbox research is retained for
> reference, but PROJECT-BRIEF section 7 excludes treasury infrastructure from the
> product. It must not be integrated into ProcureGraph unless a higher-authority
> product-spec addendum explicitly changes that scope.

Date: 2026-08-08  
Environment: Rain sandbox (`https://api-dev.raincards.xyz/v1`)  
Money: two simulated USD 2.00 ACH deposits; no real funds and no card slot consumed

## Verdict

ProcureGraph proved Rain's payment-route family against the live sandbox:

1. A user-scoped external fiat payment account was created and read back.
2. A user-scoped USD/ACH → USDC/Base payment route was created to an EVM address controlled
   by this project.
3. `POST /simulate/payment-routes` returned HTTP 202.
4. Rain created readable `transfer` transaction records for the USD 2.00 deposits.

This is an adjacent treasury capability, not a card-collateral funding endpoint. The payment
route moves fiat to a crypto address. Rain card collateral remains the distinct
`POST /simulate/collateral/fund` capability keyed by `RAIN_COLLATERAL_CONTRACT_ID`, and the
x402 benchmark remains a distinct Monad settlement rail.

The proof is not a claim of settled on-chain funding. The original transfer
`f464f5fc-a6e7-4bc2-94ae-82358a80f557` and an idempotency replay transfer
`29c523d9-6c7f-4add-92da-82212cfdb2e7` were still `processing` at final read, and Rain returned
no chain transaction hash or destination amount. The honest lifecycle proven here is:

`active route → accepted simulation → real Rain transfer record → processing`

## Scope discovery before mutation

The required read-only probes were made before any create call.

| Probe | Raw response | Result |
| --- | --- | --- |
| `GET /payment-accounts?userId={RAIN_USER_ID}` | `[]` | HTTP 200; the user is a valid route owner. |
| `GET /payment-routes?userId={RAIN_USER_ID}` | `{"paymentRoutes":[],"automations":[]}` | HTTP 200; no pre-existing route. |
| `GET /payment-accounts?companyId={RAIN_TEAM_ID}` | `{"statusCode":404,"error":"Not Found","message":"User or company not found"}` | `RAIN_TEAM_ID` is not a `companyId`. |
| `GET /payment-routes?companyId={RAIN_TEAM_ID}` | same 404 envelope | Do not copy `RAIN_TEAM_ID` into `RAIN_COMPANY_ID`. |

The resulting payment account and route both contain `userId` and omit `companyId`.

## Raw live evidence

The API key was sent only as the `Api-Key` header and is not present below. Request bodies are
the exact canonical JSON bytes emitted by
`scripts/experimental/rain_treasury_smoke.py`. Successful create
records are shown by their immediate authenticated GET readbacks; the initial run retained the
create responses in memory but stopped before rendering them when the simulation response
violated the saved response schema.

### 1. Payment account

The saved documentation's example routing number `000000000` passed the OpenAPI regex but the
live endpoint rejected it:

```json
{"statusCode":400,"error":"Bad Request","message":"Invalid routing number"}
```

The corrected request used the valid ABA number already shown elsewhere in Rain's saved
examples:

```json
{"externalFiatAccount":{"accountNumber":"123456789","bankAccountType":"checking","bankAddress":{"addressLine1":"456 Bank Ave","city":"New York","countryCode":"US","postalCode":"10002","region":"NY"},"bankName":"Test Bank","beneficiaryAddress":{"addressLine1":"123 Main St","city":"New York","countryCode":"US","postalCode":"10001","region":"NY"},"beneficiaryFirstName":"ProcureGraph","beneficiaryLastName":"Sandbox","beneficiaryType":"individual","currency":"usd","rail":"ach","routingNumber":"021000021","thirdParty":false},"nickname":"ProcureGraph treasury smoke","type":"externalFiatAccount","userId":"65f8fcac-1a1d-45d0-8b75-b32b851a75f4"}
```

Raw `GET /payment-accounts/c5efbfad-92be-43a8-ae97-716b2f3a5024` readback, HTTP 200:

```json
{"nickname":"ProcureGraph treasury smoke","type":"externalFiatAccount","externalFiatAccount":{"currency":"usd","rail":"ach","beneficiaryType":"individual","thirdParty":false,"beneficiaryFirstName":"ProcureGraph","beneficiaryLastName":"Sandbox","beneficiaryAddress":{"addressLine1":"123 Main St","city":"New York","region":"NY","postalCode":"10001","countryCode":"US"},"bankName":"Test Bank","bankAddress":{"addressLine1":"456 Bank Ave","city":"New York","region":"NY","postalCode":"10002","countryCode":"US"},"accountNumber":"123456789","routingNumber":"021000021","bankAccountType":"checking"},"id":"c5efbfad-92be-43a8-ae97-716b2f3a5024","userId":"65f8fcac-1a1d-45d0-8b75-b32b851a75f4","createdAt":"2026-08-08T21:04:16.266Z"}
```

The account is intentionally not referenced by the onramp route. Per Rain's own schema, a
payment account is a fiat destination for an on-chain → fiat offramp; an onramp's ACH source is
represented only by `{currency, rail}`.

### 2. Fiat → on-chain payment route

Raw request JSON:

```json
{"destination":{"address":{"address":"0xb24Ce01eC3101773dcE315CDfaa27cafeE7DF1dd","type":"onchain"},"currency":"usdc","rail":"base"},"source":{"currency":"usd","rail":"ach"},"userId":"65f8fcac-1a1d-45d0-8b75-b32b851a75f4"}
```

Raw `GET /payment-routes/a648095f-a8cf-4233-8d69-936260d5f9f5` readback, HTTP 200:

```json
{"id":"a648095f-a8cf-4233-8d69-936260d5f9f5","status":"active","source":{"currency":"usd","rail":"ach"},"destination":{"currency":"usdc","rail":"base","address":{"type":"onchain","address":"0xb24Ce01eC3101773dcE315CDfaa27cafeE7DF1dd"}},"createdAt":"2026-08-08T21:04:21.278Z","updatedAt":"2026-08-08T21:04:21.278Z","userId":"65f8fcac-1a1d-45d0-8b75-b32b851a75f4","depositAddress":{"type":"fiat","beneficiaryName":"Team7 Approved","beneficiaryAddress":"123 MAIN STREET, MIAMI, FL 33131, US","beneficiaryBankName":"SSB BANK","beneficiaryBankAddress":"8700 Perry Highway, Pittsburgh, PA 15237, US","accountNumber":"707320260934","routingNumber":"043087080"}}
```

The returned `depositAddress` is Rain's virtual ACH receiving account. It is the fiat ingress
surface; it is not the payment account created in step 1.

### 3. Simulated deposit

Raw request JSON with `Idempotency-Key: procuregraph-treasury-simulation-v1`:

```json
{"amount":"2.00","paymentRouteId":"a648095f-a8cf-4233-8d69-936260d5f9f5"}
```

Raw HTTP 202 response:

```json
{"success":true}
```

This differs from `SimulatePaymentRouteAsyncResponse` in `openapi.json`, which requires
`simulationId`, `flow`, `status`, and `provider`. No simulation/provider identifier is available
to ledger.

The same header and byte-identical body were replayed once to determine whether the documented
idempotency guarantee was real. Rain again returned `{"success":true}` and created a second
transfer with a different ID. The script now performs a read-before-simulate match on source,
destination, and amount so ordinary reruns do not repeat the mutation. A production adapter
must not treat the simulation idempotency header as sufficient replay protection.

### 4. Transfer readback

Raw readback for the original simulation's transaction, HTTP 200:

```json
{"id":"f464f5fc-a6e7-4bc2-94ae-82358a80f557","type":"transfer","transfer":{"source":{"amount":"2.00","currency":"usd","rail":"ach","referenceId":"4968361"},"destination":{"currency":"usdc","rail":"base","address":{"type":"onchain","address":"0xb24Ce01eC3101773dcE315CDfaa27cafeE7DF1dd"}},"fees":{"rain":{"currency":"usd","amount":"0.50","amountUSD":"0.50"},"developer":{"currency":"usd","amount":"0.00","amountUSD":"0.00"},"sender":{"currency":"usd","amount":"0.00","amountUSD":"0.00"}},"status":"processing","createdAt":"2026-08-08T21:04:22.950Z","updatedAt":"2026-08-08T21:05:33.008Z","depositAddress":{"type":"fiat","beneficiaryName":"Team7 Approved","beneficiaryAddress":"123 MAIN STREET, MIAMI, FL 33131, US","beneficiaryBankName":"SSB BANK","beneficiaryBankAddress":"8700 Perry Highway, Pittsburgh, PA 15237, US","accountNumber":"707320260934","routingNumber":"043087080"},"exchangeRate":1,"userId":"65f8fcac-1a1d-45d0-8b75-b32b851a75f4"}}
```

The replay created `29c523d9-6c7f-4add-92da-82212cfdb2e7`, also `processing`. Each USD 2.00
transfer shows a USD 0.50 Rain fee, zero developer fee, and zero sender fee. The response does
not expose the destination amount, `quoteId`, `expiresAt`, or an on-chain transaction hash even
though parts of the saved schema suggest more transfer detail.

## Discovered request/response shapes versus OpenAPI

| Surface | Saved contract | Live observation and design consequence |
| --- | --- | --- |
| Ownership | Supply either `userId` or `companyId`. | `userId` works. `RAIN_TEAM_ID` as `companyId` returns 404. Both created records are user-scoped. |
| Payment account | External fiat account with individual/business discriminator. | Individual shape works with first/last name. Regex-valid `000000000` is rejected; `021000021` works. |
| Onramp source | `{currency: usd, rail: ach|wire}`. | Confirmed. It has no payment-account reference. |
| Onramp destination | Crypto currency, chain rail, direct on-chain address. | `{currency: usdc, rail: base, address: {type: onchain, address: 0x…}}` works. |
| Route response | Active route plus fiat `depositAddress`. | Confirmed, including Rain-issued ACH account/routing details. |
| Simulation response | Required `simulationId`, `flow`, `status`, `provider`. | Live response is only `{"success":true}` with HTTP 202. |
| Simulation idempotency | Same key should replay one simulation. | Byte-identical replay created a second transfer. Durable query-before-act is mandatory. |
| Transfer progression | Pending/intermediate/completed transfer lifecycle. | Records are real and readable but remained `processing`; settlement is not proven. |
| Transfer provenance | Detailed transfer object. | Route-correlatable source/destination and transfer ID exist; no chain hash or destination amount exists yet. |

## Environment inventory

Do not edit `.env` as part of this proof. Invoke the script with the live flag explicitly:

```bash
cd backend
LIVE_RAIN_SANDBOX=1 uv run python ../scripts/experimental/rain_treasury_smoke.py
```

The current tenant already has the matching account, route, and transfer, so the script's
read-before-simulate guard will reuse them and issue only GETs. On a fresh tenant it creates the
records and submits one simulation.

| Variable | Value / instruction |
| --- | --- |
| `LIVE_RAIN_SANDBOX` | Set to `1` only for the explicit live run. Mock remains the application default. |
| `RAIN_API_BASE_URL` | `https://api-dev.raincards.xyz/v1` |
| `RAIN_API_KEY` | Use the existing sandbox key; never commit or print it. |
| `RAIN_USER_ID` | `65f8fcac-1a1d-45d0-8b75-b32b851a75f4` |
| `X402_SPARE_BUYER_ADDRESS` | `0xb24Ce01eC3101773dcE315CDfaa27cafeE7DF1dd`; controlled EVM destination used for this proof. |
| `RAIN_TREASURY_SMOKE_AMOUNT` | Optional; defaults to the documented minimum `2.00`. |
| `RAIN_COMPANY_ID` | Leave unset. No company ID was discovered. |
| `RAIN_TEAM_ID` | Do not send as `companyId`; the live API returns 404. |
| `RAIN_COLLATERAL_CONTRACT_ID` | Not used by payment routes; keep it only for the separate collateral simulation. |

There are no new secret values to add. A future production-quality beat should use a dedicated
`RAIN_TREASURY_ONCHAIN_ADDRESS` rather than borrowing the spare x402 address, but no such value
was required or added for this sandbox proof.

## Mission funding-beat design

### Honest sequence

A mission must not credit its budget when Rain merely accepts a simulation or while the transfer
is `processing`. The money-safe sequence is:

1. Create the mission and its zero-balance budget accounts.
2. Persist a durable funding operation and idempotency intent before external I/O.
3. `TreasuryFundingPort.submit(request)` returns route/transfer provenance and appends
   `treasury.funding_submitted`.
4. `TreasuryFundingPort.status(transfer_id)` or a verified Rain transfer webhook observes a
   terminal completed transfer with a usable credited amount/reference.
5. In one UoW transaction, post the funding journal entry and append `treasury.funded`.
6. Only then allocate the mission pool and begin x402 benchmarking/card issuance.

`treasury.funded` therefore means settled, not requested. If the sandbox never progresses beyond
`processing`, the live mission must stop before spending rather than relabeling the transfer.

### Consumer-owned port

The application port should expose only the mission consumer's needs, not Rain DTOs:

```python
class TreasuryFundingPort(Protocol):
    async def submit(self, request: TreasuryFundingRequest) -> TreasuryFundingReceipt: ...
    async def status(self, transfer_id: str) -> TreasuryFundingStatus: ...
```

`TreasuryFundingRequest` owns mission ID, amount in integer USD minor units, destination address,
and a durable operation key. `TreasuryFundingReceipt` owns provider, route ID, transfer ID,
source/destination rails, requested amount, fees when known, provider status, and SHA-256 digests
of raw request/response evidence. It must not expose virtual bank account details to the public
ledger.

Composition would select `LiveRainTreasuryFundingAdapter` only when `LIVE_RAIN_SANDBOX=1` and a
deterministic adapter otherwise. Both return the same application records. The live adapter must
query accounts/routes/transfers before mutation and bind a discovered transfer ID to the durable
operation row; the observed simulation endpoint cannot provide replay safety by itself.

### Hash-chained ledger provenance

The proposed submitted payload is structured and contains no free text:

```json
{
  "amount_minor": 200,
  "currency": "USD",
  "provider": "rain",
  "payment_route_id": "a648095f-a8cf-4233-8d69-936260d5f9f5",
  "transfer_transaction_id": "f464f5fc-a6e7-4bc2-94ae-82358a80f557",
  "provider_status": "processing",
  "source_currency": "usd",
  "source_rail": "ach",
  "destination_currency": "usdc",
  "destination_rail": "base",
  "destination_address": "0xb24Ce01eC3101773dcE315CDfaa27cafeE7DF1dd",
  "raw_response_sha256": "<digest>"
}
```

The later `treasury.funded` payload must carry the same route/transfer IDs plus the terminal
provider status, exact credited amount and currency, fee amounts, and on-chain transaction hash
when Rain actually exposes one. The existing ledger head repository must append both events so
their sequence and hashes remain authoritative.

### Mock-default compatibility decision

A deterministic adapter can emit the same event types with deterministic provider references,
allowing UI/read-model code to remain adapter-neutral. However, adding any event to the existing
hash-chained mission ledger necessarily changes sequence numbers, event hashes, the final head,
and serialized fixtures. It is mathematically impossible to add `treasury.funded` while keeping
the current complete ledger bytes identical.

The safe options are:

1. Version the demo fixture/ledger contract and intentionally update expected bytes; or
2. Keep this as an explicit adjacent live proof until the demo is allowed a ledger-contract
   version bump.

Emitting the event only in live mode would preserve default bytes but violate the requirement
that mock and live adapters expose the same application behavior. Relabeling `pool.allocated`
would also change payload bytes/hashes and conflate funding with allocation.

## Step 3 disposition

Stopped after proof and design at the coordinator's direction. No application port, live adapter,
composition branch, graph node, payment saga, ledger schema, fixture, or `.env` file was changed.

This is also the technically safe stopping point: the live simulation ignored replay
idempotency, returned no documented simulation ID, has not reached a completed status, and a new
hash-chained event cannot coexist with byte-identical existing ledger fixtures. Those facts need
an explicit demo-contract decision before touching the shared money saga.

## Verification

- Live Rain: account created/read, route created/read, simulation HTTP 202, two transfer records
  read (the second is the deliberate identical-key replay probe).
- `scripts/experimental/rain_treasury_smoke.py`: exact JSON capture, sandbox-host allowlist,
  explicit live flag,
  user-scoped ownership, read-before-simulate replay guard.
- Mock HTTP suite: 29 tests, 100% statement and branch coverage for the script.
- No card was created and no card creation slot was consumed.
